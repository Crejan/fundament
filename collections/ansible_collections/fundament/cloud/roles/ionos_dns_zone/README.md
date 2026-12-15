# ionos_dns_zone

Reconciles one IONOS Hosting DNS zone against the declared record list, on the controller: adds what
is missing, updates what differs, deletes only what `ionos_dns_zone_remove` names. The playbook
`fundament.cloud.sync_public_dns` binds it from `public_records`.

A call with neither a record nor a withdrawal is refused as a caller's mistake; the playbook
ends before the role where the model has neither.

A check run reads the zone, writes nothing and says what it would write. Both runs name each record
they add, update or delete before writing: name, type, and for an update each field that differs
(content, ttl, prio, disabled) with the live and the declared value. A long content is shortened to its
ends and its length. The writing tasks carry the token and are `no_log`; the report is a task of its
own that holds no header.

Inputs: `meta/argument_specs.yml`. Required: `ionos_dns_zone_token`, `ionos_dns_zone_name`.

Traps: A, AAAA and CNAME match on name and type and update in place; TXT, MX, CAA, SRV and NS match on
content too, since several values at a name are ordinary DNS (`mode` overrides per record). A record
that vanishes from the model stays in the zone until `remove` lists it, whole or by `values`. A TXT
value over 255 octets is sent as several quoted strings and matches however it comes back. A bucket is never called
`update`: Jinja resolves `plan.update` to the dict method and the loop iterates nothing.
