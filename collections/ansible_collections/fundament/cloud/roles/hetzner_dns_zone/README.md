# hetzner_dns_zone

Reconciles one Hetzner DNS zone (the Cloud API, `community.dns` 3.5's `hetzner_api_token`
path) against the declared record list, on the controller: asserts the record sets that
differ, deletes only what `hetzner_dns_zone_remove` names. The playbook
`fundament.cloud.sync_public_dns` binds it from `public_records` where the provider's driver is
`hetzner`.

Inputs: `meta/argument_specs.yml`. Required: `hetzner_dns_zone_token`, `hetzner_dns_zone_name`.

Traps: the API works in record sets, so the plan (filter `hetzner_dns_plan`) does too: A, AAAA
and CNAME replace their set with the declared value; TXT, MX, CAA, SRV and NS keep the live
siblings and add the declared values beside them (`mode` overrides per record). An MX or SRV
`prio` joins the value as its first word. A set that vanishes from the model stays until
`remove` lists it. The token is the project's Cloud API token, not the retired DNS console's.
