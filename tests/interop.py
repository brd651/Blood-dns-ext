#!/usr/bin/env python3
"""Independent local peer. Only test inputs and programs use Python."""
import os
import socket
import struct
import threading
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BLOOD = os.environ.get("BLOOD", "blood")


def literal(data):
    return "[" + ",".join(str(b) + "u8" for b in data) + "]"


def run_fixtures(source, name):
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        shutil.copyfile(ROOT / "workspace.blood", project / "workspace.blood")
        for directory in ("packages", "examples"):
            shutil.copytree(ROOT / directory, project / directory)
        package, = (project / "packages").iterdir()
        (package / "independent_tests.blood").write_text("namespace " + name + "\n\n" + source)
        subprocess.run([BLOOD, "test", name, "--engine", "native", "--release", "--guard=underflow"],
                       cwd=project, check=True, timeout=180)

EXAMPLE = b"\x07example\x04test\0"
ALIAS = b"\x05alias\x04test\0"
LOOP = b"\x04loop\x04test\0"


def record(kind, ttl, data, owner=b"\xc0\x0c"):
    return owner + struct.pack("!HHIH", kind, 1, ttl, len(data)) + data


def negative(code, zone=b"\x04test\0"):
    soa = b"\x02ns\xc0\x14\x04host\xc0\x14" + struct.pack("!5I", 1, 600, 300, 10000, 17)
    return (struct.pack("!6H", 42, 0x8580 + code, 1, 0, 1, 0) + EXAMPLE +
            struct.pack("!2H", 28, 1) + record(6, 25, soa, zone))


source = r'''
test "independent cross-reply aliases and response deduplication" {
 provide { std.sys.Random.Live, Linux, std.Unsafe } {
  let server = Server.V4 { ip: 0x7f000001, port: PORT }
  let resolver = Resolver.new([server],1,2000000000)?
  let name = Name.parse(b"example.test")?
  let until = std.perf.now_ns()+7000000000
  let result = resolver.dual(name,until)
  let .Some(v4) = result.ipv4 else { assert false; return }
  let .Some(v6) = result.ipv6 else { assert false; return }
  assert v4.ttl == 9 && v4.len() == 1 && v4.get(0) is .Some(.V4 { addr: 0x7f000001 })
  assert v6.ttl == 9 && v6.len() == 1 && v6.get(0) is .Some(.V6 { hi: 0, lo: 1 })
  let loop_name = Name.parse(b"loop.test")?
  assert (try resolver.addresses(loop_name,.A,until)) is .Err(.Protocol)
  assert resolver.metrics().queries == 6
 }
}

test "negative lifetimes require a matching SOA and name" {
 let name = Name.parse(b"example.test")?
 let nx = NEG_NAME
 let empty = NEG_EMPTY
 let wrong = BAD_ZONE
 assert negative_ttl(nx,42,name,.Aaaa) is .Some((.NameMissing,17))
 assert negative_ttl(empty,42,name,.Aaaa) is .Some((.TypeMissing,17))
 assert negative_ttl(nx,42,name,.A).is_none()
 assert negative_ttl(wrong,42,name,.Aaaa).is_none()
 assert negative_ttl(nx[0..nx.len()-1],42,name,.Aaaa).is_none()
}
'''
source = (source.replace("NEG_NAME", literal(negative(3))).replace("NEG_EMPTY", literal(negative(0)))
          .replace("BAD_ZONE", literal(negative(3, b"\x03bad\0"))))


def respond(udp):
    for owner, kind, target in [(EXAMPLE, 1, ALIAS), (ALIAS, 1, None),
                                (EXAMPLE, 28, ALIAS), (ALIAS, 28, None),
                                (LOOP, 1, ALIAS), (ALIAS, 1, LOOP)]:
        data, addr = udp.recvfrom(1024)
        assert data[12:] == owner + struct.pack("!HH", kind, 1)
        if target:
            answers = [record(5, 9, target)]
        else:
            ip = socket.inet_pton(socket.AF_INET6, "::1") if kind == 28 else bytes([127, 0, 0, 1])
            answers = [record(kind, 150, ip), record(kind, 90, ip)]
        message = (data[:2] + struct.pack("!5H", 0x8180, 1, len(answers), 0, 0)
                   + data[12:] + b"".join(answers))
        udp.sendto(bytes([data[0] ^ 1]) + message[1:], addr)
        udp.sendto(message, addr)
    done.set()


with socket.socket(type=socket.SOCK_DGRAM) as sock:
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(120)
    done = threading.Event()
    threading.Thread(target=respond, args=(sock,), daemon=True).start()
    run_fixtures(source.replace("PORT", str(sock.getsockname()[1])), "blood_dns_ext")
    assert done.wait(5)
print("PASS loopback UDP aliases, duplicate records, ID filtering, cycles and negative SOA lifetimes")

# Scripted peer for host coordination, discovery and cache behavior.
import collections
import select
import time

class ScriptedPeer:
    def __init__(self):
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp.bind(self.udp.getsockname())
        self.tcp.listen(8)
        self.stop = threading.Event()
        self.counts = collections.Counter()
        self.errors = []
        self.thread = threading.Thread(target=self.run, daemon=True)

    @staticmethod
    def question(data):
        p, labels = 12, []
        while data[p]:
            length = data[p]
            labels.append(data[p+1:p+1+length])
            p += 1 + length
        p += 1
        kind, cls = struct.unpack_from("!HH", data, p)
        assert cls == 1
        return b".".join(labels), kind, data[12:p+4]

    def reply(self, data, stream=False):
        name, kind, question = self.question(data)
        self.counts[(name, kind, "tcp" if stream else "udp")] += 1
        if name == b"slow.test" and kind == 28:
            return None
        if name == b"slow6.test" and kind == 1:
            return None
        if name == b"missing.test":
            soa = b"\x02ns\x04test\0\x04host\x04test\0" + struct.pack("!5I", 1, 60, 30, 600, 17)
            return (data[:2] + struct.pack("!5H", 0x8183, 1, 0, 1, 0) + question +
                    record(6, 25, soa, b"\x04test\0"))
        if name == b"nodata.test" and kind == 1:
            soa = b"\x02ns\x04test\0\x04host\x04test\0" + struct.pack("!5I", 1, 60, 30, 600, 17)
            return (data[:2] + struct.pack("!5H", 0x8180, 1, 0, 1, 0) + question +
                    record(6, 25, soa, b"\x04test\0"))
        if name == b"alias2.test":
            answers = [record(5, 2, b"\x06target\x04test\0")]
        elif kind == 33:
            answers = [record(33, 30, struct.pack("!HHH", 1, 2, 443) + b"\x06target\x04test\0")]
        elif kind == 16:
            answers = [record(16, 15, b"\x03abc\x03def")]
        elif kind == 28:
            answers = [record(28, 30, socket.inet_pton(socket.AF_INET6, "::1"))]
        else:
            answers = [record(1, 30, b"\x7f\0\0\1")]
        return data[:2] + struct.pack("!5H", 0x8180, 1, len(answers), 0, 0) + question + b"".join(answers)

    def run(self):
        try:
            while not self.stop.is_set():
                ready, _, _ = select.select([self.udp, self.tcp], [], [], .1)
                for sock in ready:
                    if sock is self.tcp:
                        conn, _ = self.tcp.accept()
                        with conn:
                            conn.settimeout(2)
                            def exact(n):
                                out = b""
                                while len(out) < n:
                                    part = conn.recv(n-len(out))
                                    if not part: raise EOFError()
                                    out += part
                                return out
                            size, = struct.unpack("!H", exact(2))
                            answer = self.reply(exact(size), True)
                            framed = struct.pack("!H", len(answer)) + answer
                            for part in (framed[:1], framed[1:3], framed[3:]):
                                conn.sendall(part)
                        continue
                    data, addr = self.udp.recvfrom(1024)
                    name, kind, question = self.question(data)
                    if name == b"wrongtc.test":
                        wrong = b"\x05other\x04test\0" + struct.pack("!HH", kind, 1)
                        self.udp.sendto(data[:2] + struct.pack("!5H", 0x8380, 1, 0, 0, 0) + wrong, addr)
                    if name == b"tcp.test":
                        self.counts[(name, kind, "udp")] += 1
                        self.udp.sendto(data[:2] + struct.pack("!5H", 0x8380, 1, 0, 0, 0) + question, addr)
                        continue
                    answer = self.reply(data)
                    if answer is not None: self.udp.sendto(answer, addr)
        except BaseException as exc:
            self.errors.append(repr(exc))

    def close(self):
        self.stop.set()
        self.thread.join(timeout=3)
        self.udp.close()
        self.tcp.close()

scripted_source = r'''
priv fn exercise_host(server: Server, text: [u8], policy: HostPolicy) -> HostOutcome
 needs { Linux, std.Unsafe, std.sys.Random } fails { Error } {
 let resolver = Resolver.new([server],1,100000000)?
 let coordinator = ResolverCoordinator.new(8,128)?
 let name = Name.parse(text)?
 let until = std.perf.now_ns()+400000000
 let host = HostLookup.start(mut coordinator,resolver,name,1,until,policy)?
 let result: Option<HostOutcome> = .None
 while result.is_none() && std.perf.now_ns() < until+100000000 {
  if host.ticket(.A) is .Some(t) { coordinator.advance(t); coordinator.release_retired(t) }
  if host.ticket(.Aaaa) is .Some(t) { coordinator.advance(t); coordinator.release_retired(t) }
  host.collect(mut coordinator)
  result = host.result()
 }
 host.close(mut coordinator)
 coordinator.shutdown()
 let .Some(done) = result else { fail Error.Timeout }
 done
}
test "scripted peer exercises partial strict and alias family lookups" {
 provide { std.sys.Random.Live, Linux, std.Unsafe } {
  let server = Server.V4 { ip: 0x7f000001, port: PORT }
  let partial = exercise_host(server,b"slow.test",.Partial)?
  assert partial is .Resolved { host: h } && h.ipv4 is .Found { .. } && h.ipv6 is .Failed { .. }
  let strict = exercise_host(server,b"slow6.test",.Strict)?
  assert strict is .Failed { .. }
  let alias = exercise_host(server,b"alias2.test",.Partial)?
  assert alias is .Resolved { host: h } && h.ipv4 is .Found { answers: a, .. } && a.len() == 1
 }
}
test "scripted peer matches question before TCP fallback and serves split TCP" {
 provide { std.sys.Random.Live, Linux, std.Unsafe } {
  let server = Server.V4 { ip: 0x7f000001, port: PORT }
  let until = std.perf.now_ns()+3000000000
  let wrong = resolve(server,Name.parse(b"wrongtc.test")?,.A,until)?
  assert wrong.len() == 1
  let tcp = resolve(server,Name.parse(b"tcp.test")?,.A,until)?
  assert tcp.len() == 1
  let srv = discover(server,Name.parse(b"_svc.test")?,.Srv,until)?
  assert srv.records.len() == 1
  assert srv.records[0] is .Srv { port: 443, .. }
  let txt = discover(server,Name.parse(b"_svc.test")?,.Txt,until)?
  assert txt.records.len() == 1
 }
}
test "scripted peer caches NX across families and NODATA only by type" {
 provide { std.sys.Random.Live, Linux, std.Unsafe } {
  let servers: Vec<Server> = []
  servers.push(.V4 { ip: 0x7f000001, port: PORT })
  let options = ConfigOptions { use_files: false, attempts: 1, slice_ns: 1000000000, overrides: servers }
  let snapshot = load_config(options,1)?
  let resolver = CachedResolver.new(snapshot,8,60)?
  let until = std.perf.now_ns()+3000000000
  let missing = Name.parse(b"missing.test")?
  let nodata = Name.parse(b"nodata.test")?
  let _ = resolver.resolve_host(missing,until)
  let _ = resolver.resolve_host(missing,until)
  let result = resolver.resolve_host(nodata,until)
  assert result.ipv6 is .Found { answers: a, .. } && a.len() == 1
  let _ = resolver.resolve_host(nodata,until)
 }
}
'''
peer = ScriptedPeer()
peer.thread.start()
try:
    run_fixtures(scripted_source.replace("PORT", str(peer.udp.getsockname()[1])), "blood_dns_ext")
finally:
    peer.close()
assert not peer.errors, peer.errors
assert peer.counts[(b"wrongtc.test", 1, "tcp")] == 0
assert peer.counts[(b"tcp.test", 1, "tcp")] == 1
assert peer.counts[(b"missing.test", 1, "udp")] == 1
assert peer.counts[(b"missing.test", 28, "udp")] == 0
assert peer.counts[(b"nodata.test", 1, "udp")] == 1
assert peer.counts[(b"nodata.test", 28, "udp")] == 1
print("PASS scripted host policy, aliases, scoped negatives, matching, split TCP and discovery")

class EdnsPeer(ScriptedPeer):
    def question(self, data):
        name, kind, question = ScriptedPeer.question(data)
        assert data[10:12] == b"\0\1"
        opt = data[12+len(question):]
        assert len(opt) == 11 and opt[:3] == b"\0\0\x29"
        size, = struct.unpack("!H", opt[3:5])
        assert 512 <= size <= 1232
        assert opt[5:] == b"\0"*6
        return name, kind, question

    def reply(self, data, stream=False):
        answer = super().reply(data, stream)
        if answer is None: return None
        opt = b"\0\0\x29" + struct.pack("!H", 1232)
        opt += b"\0\x01\0\0\0\0" if self.question(data)[0] == b"badversion.test" else b"\0"*6
        return answer[:10] + b"\0\1" + answer[12:] + opt

edns_source = r'''
test "EDNS opt in with bounded response and TCP fallback" {
 provide { std.sys.Random.Live, Linux, std.Unsafe } {
  let server = Server.V4 { ip: 0x7f000001, port: PORT }
  let profile = EdnsProfile.new(1232)?
  let until = std.perf.now_ns()+3000000000
  let a = resolve_edns(server,Name.parse(b"edns.test")?,.A,profile,until)?
  assert a.len() == 1
  let tcp = resolve_edns(server,Name.parse(b"tcp.test")?,.A,profile,until)?
  assert tcp.len() == 1
  let srv = discover_edns(server,Name.parse(b"_svc.test")?,.Srv,profile,until)?
  assert srv.records.len() == 1
  assert (try resolve_edns(server,Name.parse(b"badversion.test")?,.A,profile,until)) is .Err(.Protocol)
 }
}
'''
edns = EdnsPeer()
edns.thread.start()
try:
    run_fixtures(edns_source.replace("PORT", str(edns.udp.getsockname()[1])), "blood_dns_ext")
finally:
    edns.close()
assert not edns.errors, edns.errors
assert edns.counts[(b"tcp.test", 1, "tcp")] == 1
assert edns.counts[(b"badversion.test", 1, "udp")] == 1
print("PASS opt-in EDNS size, version rejection, discovery and TCP fallback")
