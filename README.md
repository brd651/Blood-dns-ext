# Blood DNS

A bounded DNS codec, positive TTL cache and Linux resolver for Blood 0.0.25
on x86-64. The resolver uses native Linux interfaces and no external libraries.

Import `blood_dns`. `Name.parse` accepts ASCII host labels, underscores and
an optional final dot. Names are compared case-insensitively. `query` writes
an A or AAAA query into caller storage. `response` checks the transaction,
question and record bounds, follows answer-section CNAMEs and returns
addresses with the minimum relevant TTL. Compressed names have bounded
backward pointer traversal. Unsupported records are skipped. Malformed
responses, truncation and DNS response codes are reported explicitly.

For `resolve`, provide `blood_dns.Linux` and `std.Unsafe`. Supply a server
address in network octet order, its host-order port, a name, query type and
an absolute `std.perf.now_ns()` deadline. The resolver uses a connected UDP
socket with a random transaction ID and retries truncated replies over TCP
within the same deadline. Each call resolves one record type. It does not
read system resolver configuration, apply search domains or provide DNSSEC
validation. Configure a trusted server explicitly.

`Cache.new` sets a bounded entry count and maximum TTL. `Cache.put` and
`Cache.get` take monotonic seconds from the caller. Entries expire at the
specified time, zero-TTL and empty results are not cached, and cache hits
report remaining TTL. A zero-TTL or empty refresh invalidates the previous
entry for the same name and query type. The cache is intended for single-owner use.

Native tests cover wire encoding, compressed names, malformed records,
expiry, invalidation, a loopback UDP mock and real UDP-to-TCP fallback on
the same ephemeral loopback port. The default demo performs a silent
in-memory self-check without contacting a DNS server.

## Build on Linux x86-64

Use Blood 0.0.25 with its bundled standard library, Clang 21, GNU Make
and coreutils. Set `BLOOD` and `BLOOD_CC` if they are outside PATH.
`make verify` checks the workspace, runs the native tests at one thread,
repeats them optimized at four threads with underflow guards and runs
the release example. The example exits silently on success.

```sh
make verify
.work/dns_demo
```

For a separate static build, set `RUNTIME` to a local blood-runtime 1.15.0
checkout and run `make static` with GNU binutils installed. The default
path is `../blood-runtime`. The target links the example with the native
Blood Linux host and checks the executable for dynamic dependencies.
