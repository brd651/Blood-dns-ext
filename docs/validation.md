# Blood-dns compatibility and validation

## 1.3.0

Native tests cover receipt-time expiry, delayed publication, zero TTL
replacement and negative answer scope. Scripted loopback peers cover
question matching, aliases, partial replies, discovery and EDNS(0).
Run `make adapters` to check coordinator readiness and cancellation.
Run `python3 tests/dn06_go_compare.py` for the Go 1.27.5 discovery peer.
The policy cache separates the legacy seconds API from nanosecond entries.

See the [1.3 API snapshot](api-1.3.txt), [migration notes](../CHANGELOG.md)
and [release checks](release.md).

## 1.2.0

The coordinator owns sockets independently of its subscribers. The adapter
tests drive epoll through a UDP-to-TCP switch and check shared work with
100 subscriptions. Detach before retiring the old descriptor or cancelling
the last ticket. Cached results carry the active configuration generation.
The peer tests use loopback with explicit local servers.

See [release checks](release.md) and the [1.2 API snapshot](api-1.2.txt).

## Historical 1.0.0 baseline

The original single-server resolve call remains available. Use
`Resolver` for failover and bounded alias follow-up. Callers choose whether
to load hosts and resolver configuration bytes, expand search suffixes and
cache outcomes. The two cache types count access via `lookup`. Refresh or
invalidate a name and query type explicitly. A transport timeout cannot
establish a negative answer.

Native tests cover local UDP, TCP fallback, failover, ticket lifetime,
cancellation, cache expiry and bounded configuration input. The independent
UDP peer sent mismatched IDs, duplicate IPv4 and IPv6 addresses, aliases
split across replies and a cycle. The regression checks address
deduplication and minimum TTL. Synthetic authority SOAs exercise negative
lifetimes. A separate application in Blood-http uses the
[optional runtime adapter](../adapters/runtime/) to receive a DNS answer
over epoll. No public DNS service is needed.

A Session implements one nonblocking UDP exchange. The caller drives
readiness, closes the session and selects the full resolver for TCP
fallback. DNSSEC, authoritative service and encrypted DNS are outside scope.

### Historical release checks

Linux x86-64, Blood 0.0.25 and its bundled standard library, Clang 21,
GNU Make, binutils, coreutils and Python 3 were used. Set `BLOOD` and
`BLOOD_CC` to absolute paths if required. For static linking and optional
runtime integration set `RUNTIME` to Blood-runtime 1.15.0. By default it
is the adjacent `../blood-runtime` directory.

* `make verify` passed all 17 core tests at one scheduler thread
  and all 17 again at four threads with release optimization and underflow
  guards. The ordinary release demo ran successfully.
* `make api` checks the [core package snapshot](api-1.0.txt) with 69
  declarations and the package capability manifest. It excludes optional adapters.
* `make static` ran the demo with the native Blood host. ELF inspection
  found no dynamic interpreter or shared-library dependencies.
* Run `make interop` and `make adapters`. The optional Blood-http consumer has a separate adapter check.
* `make qualify` runs these checks and builds source and Linux x86-64
  archives with SHA-256 checksums in `.work/dist`. To verify an extracted
  archive, run `sha256sum -c SHA256SUMS` inside its root.

Python is used for test peers and release tooling only. Applications use
the Blood package directly. Use the [example manifest](../examples/dns/package.blood)
as the starting point for a path dependency.
