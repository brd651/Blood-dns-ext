# Blood-dns

## 2.0.0

Breaking: use `blood_dns_ext` from `packages/dns_ext` and the renamed optional adapters. The project directory is `blood-dns-ext`.

Use `PolicyCache` with monotonic nanoseconds and an explicit generation. Replace the positive and negative caches and second-based methods with `get_at`, `lookup_at`, `put_positive_at` and `put_negative_at`. Wire lookups require `std.sys.Random`. Address parsing follows the standard library and rejects ambiguous leading-zero IPv4 octets.

See [feature contracts and migration](docs/features.md) for the new boundaries.

## 1.3.0

Normalize TTLs, expire results from receipt, reject mismatched questions
before TCP fallback and scope negative answers to validated names or types.
Add coordinated dual-family lookups, bounded discovery queries, literal
and search handling and an explicit EDNS(0) profile.

Callers constructing `ClassifiedAnswer` literals must supply `proof: .None`
when no validated negative proof is available. Use `HostLookup` for
concurrent families and the nanosecond cache for precise expiry. The
synchronous convenience path shares its deadline between sequential
families.

## 1.2.0

Checks expiry before dispatch. Adds explicit configuration, per-family results, cache policy, nonblocking TCP fallback and independent subscriptions. Deadlines use monotonic nanoseconds. Existing Flights retains its original ownership rules.

The source kit includes the 1.0 API baseline and the current core and adapter snapshot. Rebuild consumers with the selected compiler. Existing source entry points remain available.
