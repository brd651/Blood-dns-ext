# Blood DNS 1.3.0

Normalize TTLs, expire results from receipt, reject mismatched questions
before TCP fallback and scope negative answers to validated names or types.
Add coordinated dual-family lookups, bounded discovery queries, literal
and search handling and an explicit EDNS(0) profile.

Callers constructing `ClassifiedAnswer` literals must supply `proof: .None`
when no validated negative proof is available. Use `HostLookup` for
concurrent families and the nanosecond cache for precise expiry. The
synchronous convenience path shares its deadline between sequential
families.

[Release changes](CHANGELOG.md) · [Verification and rollback](docs/release.md) · [Reporting issues](SECURITY.md)

Native Blood client resolver and DNS wire codec for Linux x86-64. The
workspace targets Blood 0.0.25 and its standard library. Build with
`make verify` and optionally `make static` with the adjacent Blood-runtime
checkout. Set BLOOD and BLOOD_CC when the tools are outside PATH.

## Resolver

Import `blood_dns`. Parse a name with `Name.parse`. Construct a
`Resolver.new` with up to eight explicit servers, one to four attempts and
a per-attempt time budget in nanoseconds. Provide `blood_dns.Linux` and
`std.Unsafe` for `lookup` or `addresses`. Pass an absolute
`std.perf.now_ns()` deadline. The resolver retries across servers within
that deadline. A truncated UDP response retries over TCP against the same
server. `addresses` follows aliases across replies with a bounded hop count.
`dual` queries A and AAAA independently under the same deadline. Metrics
count logical queries, retries and failures.

`resolve` remains available for a single server and query type. It validates
transaction IDs, questions and record bounds. Names use ASCII case folding.
The codec limits records to 256 and compression pointer traversal to 128
steps. DNSSEC, encrypted DNS and authoritative service are outside scope.

## Configuration and caching

`Config.parse` accepts up to 64 KiB of resolv.conf content with numeric
IPv4 and hexadecimal IPv6 nameservers. Unsupported directives are counted. `Config.resolver`
constructs a resolver. `hosts_lookup` accepts hosts-file bytes with IPv4
and hexadecimal IPv6 addresses and aliases. File access and precedence are controlled by the
caller. Scoped IPv6 and embedded IPv4 notation are not implemented.

Explicit Name-based lookups are absolute. Opt into search expansion with
`Config.search` and `Search.candidates`. Search honors up to six suffixes,
`options ndots:N` from 0 through 15, and a trailing dot for absolute names.
The last search or domain directive wins. Callers can try the returned
candidates under one deadline. Other resolver options are ignored.

`Cache` stores positive answers with bounded TTL. `NegativeCache` stores
explicitly confirmed negative results by name and type. Supply the
SOA-derived lifetime for authoritative negative answers only. The
`negative_ttl` helper validates the question and enclosing authority SOA. Do not cache
timeouts or temporary failures. Both caches take monotonic seconds.

## Shared work

`Flights` is a bounded, single-owner coordinator. Join a name and type to
receive an owner or waiter ticket. The owner performs the lookup and calls
`complete` with either a result or error. Waiters poll their tickets and
release them when finished or cancelled. The owner must publish cancellation
if work is abandoned while other waiters remain. Releasing an unfinished
owner automatically publishes Closed to remaining waiters. Tickets identify
individual subscribers and their coordinator. Duplicate releases and
completion by a waiter are rejected.
Integrate polling with the application's own readiness and scheduling
mechanism. The coordinator does not start threads or perform network I/O.

## Validation

The native tests include wire boundaries, cache expiry, config parsing,
shared ticket lifecycle, local UDP replies and UDP-to-TCP fallback.
The default demo runs an offline self-check. Use the matching compiler and
run both normal and optimized native tests with `make verify`.

## Nonblocking sessions

`Session.start` sends one UDP query and owns its nonblocking socket.
Register the borrowed `fd` for readability and call `poll` until a result
arrives or the absolute deadline expires. Close the session on completion
or cancellation. A truncated result requires a TCP lookup through
`resolve`. Session creation can wait for socket connection readiness.
Use `Flights` to share one session among multiple callers. The coordinator
is single-owner and the application drives readiness and cancellation.

## Cache and sharing statistics

Use `Cache.lookup` and `NegativeCache.lookup` to count hits and misses.
Their `stats` methods return cumulative counters. Existing `get` calls
remain uncounted. Use `invalidate` with a name and query type to expire the
matching entry. Refresh by calling `put` with a new validated result.

`Flights.stats` counts joins to existing work and successful cancellations.
Use `cancel` to release a subscription while incrementing the cancellation
counter. Cancelling an owner publishes Closed to remaining waiters.

## Runtime readiness

The [blood_dns_runtime adapter](adapters/runtime/) registers an existing
session with a `brt_events.Poller`. Pass the matching event and session
to `Interest.receive`. Detach from the same poller before closing the
session. The owner still enforces the deadline and drives cancellation.

## Release checks

Run `make qualify` to build and check the 1.3.0 artifacts. See the
[compatibility and validation notes](docs/validation.md) for migration,
optional test dependencies and known limits. The
[API snapshot](docs/api-1.3.txt) records the package grants and declarations.

## Coordinated resolution

The additive 1.2 API exposes `Resolver.resolve_host` with separate `FamilyResult`
values, monotonic nanosecond expiry and a caller-supplied configuration generation.
`ConfigOptions` and `load_config` opt into bounded Linux configuration reads.
`reload_config` constructs a new snapshot without changing the old one on failure.
`PolicyCache` isolates entries by generation and accepts validated negative TTLs.

`ResolverCoordinator` owns shared upstream work independently of subscription
tickets. Subscribe with a server, name, type, generation, subscriber deadline
and upstream deadline. Drive `advance` when the borrowed descriptor is ready
and use `poll` for the result. Cancel or release every ticket when finished.
Subscribers share a lookup only with the same name, query type, configuration
generation, ordered endpoints and retry policy. The upstream deadline belongs
to the original operation. Each subscriber retains its own deadline. Use
`ResolverCoordinator.stats` for attempts, joins, cancellations and failures.
The first subscriber can cancel without interrupting other subscribers.
The caller must enforce deadlines while no descriptor is ready. Detach poller
registrations before cancelling the last ticket or shutting down. After an
advance, refresh interest and descriptor registration. When UDP switches to TCP,
remove the old registration before calling `release_retired`. The optional
runtime adapter supplies registration helpers. Use the original HTTP authority
for HTTP Host and TLS identity when connecting to a resolved address.

For synchronous cached resolution, construct `CachedResolver` from a
`ConfigSnapshot`. Replace the snapshot and cache together after a successful
reload. `ConfigSnapshot.candidates` exposes configured search expansion.
The cache stores positive answers and validated SOA-derived negatives automatically.
Temporary failures have a separate bounded one-second backoff and never become
authoritative negatives. The wire classifier excludes truncated or mismatched
responses and unsupported negative forms from negative caching.

For asynchronous server failover use `ResolverCoordinator.subscribe_resolver`
with a configured `Resolver`. Drive `advance` on readiness and on attempt
timer expiry even when no descriptor is ready. The original upstream deadline
bounds retries. Detach the old registration and call `release_retired` after
a descriptor switch before registering the replacement. A subscriber deadline
can expire independently of the upstream deadline. On completion or timeout,
detach registrations and cancel each ticket. Retain the previous configuration
generation until its outstanding work has drained.

## Resolution contracts

Decoded RR TTLs with the high bit set are treated as zero. A validated
zero-lifetime replacement retires the previous cache entry. Use the
nanosecond `PolicyCache.get_at`, `put_positive_at` and `put_negative_at` APIs
for exact monotonic expiry. Publication retains the receipt timestamp and
cannot extend an older result. The older second-based APIs remain available
for existing consumers and use a separate cache.

Validated NXDOMAIN applies to the terminal name across A and AAAA. NODATA
remains type-specific. `negative_proof` follows bounded unambiguous CNAMEs
and accepts an enclosing IN authority SOA. Missing or ambiguous authority
data does not establish a negative cache entry. Responses must match the
entire question before a truncated UDP response can trigger TCP fallback.

`HostLookup.start` starts both address families through a coordinator under
one deadline. Drive each returned `ticket` with the coordinator and detach
readiness registrations before `collect`. Collection can replace a ticket
when following a CNAME. Reattach changed tickets. `result` returns a
`HostOutcome` when both families finish. Partial policy retains successful
families and strict policy reports temporary failures with both outcomes.
Close the lookup after detaching all registrations.

`discover` provides bounded SRV, TXT, PTR, MX, NS and CNAME queries.
`ConfigSnapshot.resolve_text` applies the configured search order under one
deadline and handles unscoped numeric literals. Use `parse_literal` to retain
numeric IPv6 scope IDs. Named interface scopes require caller resolution.

### Optional EDNS(0)

`EdnsProfile.new` accepts UDP payload sizes from 512 through 1232 bytes.
`resolve_edns` and `discover_edns` explicitly opt into one root OPT record
with version zero, zero flags and no options. Ordinary resolution defaults
remain unchanged. Responses are bounded to 16 KiB over TCP. A matching
truncated or oversized UDP reply triggers one same-server TCP exchange under
the original deadline. Responses without OPT are accepted as ordinary DNS.
Duplicate OPT, nonzero EDNS version, flags, extended RCODE or option data
are rejected. There is no automatic downgrade or unchecked retry.
