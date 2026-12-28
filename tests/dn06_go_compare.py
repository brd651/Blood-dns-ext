#!/usr/bin/env python3
"""Optional DN-06 comparison. Requires local Go 1.27.5 and Blood."""
import json
import os
from pathlib import Path
import re
import select
import shutil
import socket
import struct
import subprocess
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
GO = os.environ.get("GO", "go")
BLOOD = os.environ.get("BLOOD", "blood")


def wire(name):
    return b"".join(bytes([len(label)]) + label for label in name.rstrip(b".").split(b".")) + b"\0"


def parse_question(data):
    p, labels = 12, []
    while data[p]:
        length = data[p]
        labels.append(data[p+1:p+1+length])
        p += 1 + length
    p += 1
    kind, cls = struct.unpack_from("!HH", data, p)
    if cls != 1:
        raise ValueError("unexpected class")
    return b".".join(labels), kind, data[12:p+4]


def reply(data):
    name, kind, question = parse_question(data)
    target = wire(b"target.test")
    if kind == 33:
        value = struct.pack("!HHH", 1, 2, 443) + target
    elif kind == 16:
        value = b"\x03abc\x03def"
    elif kind == 15:
        value = struct.pack("!H", 10) + target
    elif kind in (2, 12, 5):
        value = target
    elif kind == 1 and name == b"alias.test":
        kind, value = 5, target
    elif kind == 1:
        value = b"\x7f\0\0\1"
    elif kind == 28:
        value = socket.inet_pton(socket.AF_INET6, "::1")
    else:
        return data[:2] + struct.pack("!5H", 0x8180, 1, 0, 0, 0) + question
    rr = b"\xc0\x0c" + struct.pack("!HHIH", kind, 1, 30, len(value)) + value
    return data[:2] + struct.pack("!5H", 0x8180, 1, 1, 0, 0) + question + rr


class Peer:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.stop = threading.Event()
        self.errors = []
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        try:
            while not self.stop.is_set():
                if select.select([self.sock], [], [], .1)[0]:
                    data, address = self.sock.recvfrom(4096)
                    self.sock.sendto(reply(data), address)
        except BaseException as exc:
            self.errors.append(repr(exc))

    def close(self):
        self.stop.set()
        self.thread.join(3)
        self.sock.close()


def dns_name(text):
    value = text.rstrip(".").lower()
    if not re.fullmatch(r"[a-z0-9_.-]+", value):
        raise ValueError("unexpected DNS name")
    return value


def source(go, port):
    srv = go["srv"]
    return f'''namespace blood_dns_ext
test "DN06 optional Go resolver comparison" {{
 provide {{ std.sys.Random.Live, Linux, std.Unsafe }} {{
  let server = Server.V4 {{ ip: 0x7f000001, port: {port} }}
  let until = std.perf.now_ns()+5000000000
  let srv = discover(server,Name.parse(b"_svc._tcp.test")?,.Srv,until)?
  assert srv.records.len() == 1
  let .Srv {{ priority, weight, port, target }} = srv.records[0] else {{ assert false; return }}
  assert priority == {srv["priority"]} && weight == {srv["weight"]} && port == {srv["port"]}
  assert target.same(Name.parse(b"{dns_name(srv["target"])}")?)
  let txt = discover(server,Name.parse(b"txt.test")?,.Txt,until)?
  let .Txt {{ strings }} = txt.records[0] else {{ assert false; return }}
  let joined: Vec<u8> = []
  for part in strings {{ for byte in part {{ joined.push(byte) }} }}
  let expected = b"{go["txt"]}"
  assert joined.len() == expected.len()
  for i in 0..expected.len() {{ assert joined[i] == expected[i] }}
  let mx = discover(server,Name.parse(b"mx.test")?,.Mx,until)?
  let .Mx {{ preference, target: mail }} = mx.records[0] else {{ assert false; return }}
  assert preference == {go["mx"]["preference"]} && mail.same(Name.parse(b"{dns_name(go["mx"]["target"])}")?)
  let ns = discover(server,Name.parse(b"ns.test")?,.Ns,until)?
  let .Ns {{ target: server_name }} = ns.records[0] else {{ assert false; return }}
  assert server_name.same(Name.parse(b"{dns_name(go["ns"])}")?)
  let ptr = discover(server,Name.parse(b"71.2.0.192.in-addr.arpa")?,.Ptr,until)?
  let .Ptr {{ target: reverse }} = ptr.records[0] else {{ assert false; return }}
  assert reverse.same(Name.parse(b"{dns_name(go["ptr"])}")?)
  let cname = discover(server,Name.parse(b"alias.test")?,.Cname,until)?
  let .Cname {{ target: canonical }} = cname.records[0] else {{ assert false; return }}
  assert canonical.same(Name.parse(b"{dns_name(go["cname"])}")?)
 }}
}}
'''


def main():
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off",
               GO111MODULE="off", CGO_ENABLED="0", GODEBUG="netedns0=0")
    version = subprocess.check_output([GO, "version"], env=env, text=True)
    if not re.search(r"\bgo1\.27\.5\b", version):
        raise RuntimeError("Go 1.27.5 is required for this optional comparison")
    peer = Peer()
    peer.thread.start()
    try:
        port = peer.sock.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix="blood-dns-ext-go-") as tmp:
            work = Path(tmp)
            client = work / "compare"
            subprocess.run([GO, "build", "-o", str(client), str(ROOT / "tests/dn06_go_peer.go")],
                           env=env, check=True, timeout=120)
            go = json.loads(subprocess.check_output([str(client), f"127.0.0.1:{port}"],
                                                    env=env, text=True, timeout=15))
            if not re.fullmatch(r"[a-zA-Z0-9]+", go["txt"]):
                raise ValueError("unexpected TXT fixture")
            shutil.copyfile(ROOT / "workspace.blood", work / "workspace.blood")
            for directory in ("packages", "examples"):
                shutil.copytree(ROOT / directory, work / directory)
            package, = (work / "packages").iterdir()
            (package / "go_comparison_tests.blood").write_text(source(go, port))
            subprocess.run([BLOOD, "test", "blood_dns_ext", "--engine", "native", "--release",
                            "--guard=underflow"], cwd=work, check=True, timeout=180)
    finally:
        peer.close()
    if peer.errors:
        raise RuntimeError(peer.errors)
    print("PASS DN-06 Go 1.27.5 and Blood discovery results match")


if __name__ == "__main__":
    main()
