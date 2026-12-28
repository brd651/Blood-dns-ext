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
 provide { Linux, std.Unsafe } {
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
    run_fixtures(source.replace("PORT", str(sock.getsockname()[1])), "blood_dns")
    assert done.wait(5)
print("PASS loopback UDP aliases, duplicate records, ID filtering, cycles and negative SOA lifetimes")
