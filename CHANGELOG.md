# Blood-dns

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
