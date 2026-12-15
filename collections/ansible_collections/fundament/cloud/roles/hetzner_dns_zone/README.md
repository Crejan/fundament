# hetzner_dns_zone

Reconciles one Hetzner DNS zone (the Cloud API, `community.dns` 3.5's `hetzner_api_token`
path) against the declared record list, on the controller: asserts the record sets that
differ, deletes only what `hetzner_dns_zone_remove` names. The playbook
`fundament.cloud.sync_public_dns` binds it from `public_records` where the provider's driver is
`hetzner`.

A call with neither a record nor a withdrawal is refused as a caller's mistake; the playbook
ends before the role where the model has neither.

A check run reads the zone, writes nothing and says what it would write. Both runs name each record
set they set or delete before writing: name, type, and for a set that exists its TTL and each value
that comes (`value +`) or goes (`value -`). A long value is shortened to its ends and its length. The
writing tasks carry the token and are `no_log`; the report is a task of its own that holds none.

Inputs: `meta/argument_specs.yml`. Required: `hetzner_dns_zone_token`, `hetzner_dns_zone_name`.

Traps: the API works in record sets, so the plan (filter `hetzner_dns_plan`) does too: A, AAAA
and CNAME replace their set with the declared value; TXT, MX, CAA, SRV and NS keep the live
siblings and add the declared values beside them (`mode` overrides per record). An MX or SRV
`prio` joins the value as its first word. A set that vanishes from the model stays until
`remove` lists it; a `remove` row with `values` takes only those out of the set and deletes a set
left empty. The token is the project's Cloud API token, not the retired DNS console's.
