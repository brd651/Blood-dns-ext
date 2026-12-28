# DNS wire resolution and coordination

Status: normative

Use `std.sys.Dns.resolve` for ordinary system lookup. This extension exposes typed DNS replies, TTL and SOA evidence, opt-in EDNS, discovery records, bounded retries and separate cancellation for callers sharing a lookup.

## Feature contracts

| Feature | Required behavior | Implementation | Verification |
|---|---|---|---|
| Names and messages | Validate the full question before accepting a response. Only a matching SOA can establish a negative lifetime. | [name](../packages/dns_ext/name.blood), [question](../packages/dns_ext/question.blood), [answer](../packages/dns_ext/answer.blood), [negative](../packages/dns_ext/negative.blood) | [name](../packages/dns_ext/name_tests.blood), [question](../packages/dns_ext/question_tests.blood), [answer](../packages/dns_ext/answer_tests.blood), [negative](../packages/dns_ext/negative_tests.blood) |
| Wire exchange | Use one deadline across the connected UDP query and TCP retry. Discard unmatched UDP replies and verify the TCP question. | [wire_exchange](../packages/dns_ext/wire_exchange.blood), [transaction](../packages/dns_ext/transaction.blood), [tcp](../packages/dns_ext/tcp.blood), [socket](../packages/dns_ext/socket.blood), [linux](../packages/dns_ext/linux.blood), [server](../packages/dns_ext/server.blood) | [mock](../packages/dns_ext/mock_tests.blood), [resolver](../packages/dns_ext/resolver_tests.blood) |
| Discovery and EDNS | Bound alias depth and OPT size. Skip complete unknown options and reject truncated options. | [discovery](../packages/dns_ext/discovery.blood), [discovery_lookup](../packages/dns_ext/discovery_lookup.blood), [edns](../packages/dns_ext/edns.blood) | [discovery](../packages/dns_ext/discovery_tests.blood), [edns](../packages/dns_ext/edns_tests.blood) |
| Resolver inputs | Delegate IP grammar to Blood. Keep numeric IPv6 scopes and apply explicit search and hosts rules. | [literal](../packages/dns_ext/literal.blood), [resolver_config](../packages/dns_ext/resolver_config.blood), [search](../packages/dns_ext/search.blood), [hosts](../packages/dns_ext/hosts.blood), [linux_config](../packages/dns_ext/linux_config.blood) | [literal](../packages/dns_ext/literal_tests.blood), [resolver_config](../packages/dns_ext/resolver_config_tests.blood), [search](../packages/dns_ext/search_tests.blood), [linux_config](../packages/dns_ext/linux_config_tests.blood) |
| Families and policy | Retain family outcomes and cap expiry by the earliest alias and address lifetime. | [resolver](../packages/dns_ext/resolver.blood), [result](../packages/dns_ext/result.blood), [cached_resolver](../packages/dns_ext/cached_resolver.blood) | [resolver](../packages/dns_ext/resolver_tests.blood), [host_lookup](../packages/dns_ext/host_lookup_tests.blood), [policy_cache](../packages/dns_ext/policy_cache_tests.blood) |
| Cache | Use receipt time, generations and invalidation records. Keep transient failures separate from authoritative negatives. | [policy_cache](../packages/dns_ext/policy_cache.blood), [cache_stats](../packages/dns_ext/cache_stats.blood), [failure_backoff](../packages/dns_ext/failure_backoff.blood) | [cache_refresh](../packages/dns_ext/cache_refresh_tests.blood), [cache_stats](../packages/dns_ext/cache_stats_tests.blood), [policy_cache](../packages/dns_ext/policy_cache_tests.blood) |
| Readiness and shared work | Own one query per sharing key. Releasing one subscriber leaves the others active. Reject stale readiness events. | [async_transport](../packages/dns_ext/async_transport.blood), [session](../packages/dns_ext/session.blood), [flights](../packages/dns_ext/flights.blood), [coordinator](../packages/dns_ext/coordinator.blood), [host_lookup](../packages/dns_ext/host_lookup.blood) | [session](../packages/dns_ext/session_tests.blood), [flights](../packages/dns_ext/flights_tests.blood), [coordinator](../packages/dns_ext/coordinator_tests.blood), [host_lookup](../packages/dns_ext/host_lookup_tests.blood), [runtime/adapter](../adapters/runtime/adapter_tests.blood) |

## Migration from 1.x

Use `blood_dns_ext` from `packages/dns_ext`. The project directory is `blood-dns-ext`. Update every dependency name, source path and qualified reference, including optional adapters. The [example manifest](../examples/dns/package.blood) shows the current grants.

Use `PolicyCache` with monotonic nanoseconds and an explicit generation. Replace the positive and negative caches and second-based methods with `get_at`, `lookup_at`, `put_positive_at` and `put_negative_at`. Wire lookups require `std.sys.Random`. Address parsing follows the standard library and rejects ambiguous leading-zero IPv4 octets.

For current declarations use `blood map --sig --in packages` and `blood show`. See [validation](validation.md) for the qualification steps.
