# opnsense_converge

Writes an OPNsense appliance over its MVC API from the model. Runs in
`playbooks/opnsense_converge.yml`, `--check` first; the run reports a plan for every area.

Inputs: bound items, settings, patches, subnets and the inactive areas (`fundament_model.opnsense`), the URL, the API
pair, `disposable`; per host `opnsense_converge_areas`, `_delegate`, `_validate_certs`,
`_seed_prefix`; by level `_cert_days`, `_cert_renew_days`; given with `-e`: `_target_confirmed`, `_takeover`.

Traps: `setBase` is an upsert that takes a caller's uuid, so identity is derived and `add<Item>` is
never called; a changed seed writes a second item. The uuid is v4-shaped because `isUUID` rejects
anything else. An item must carry a description: a miss answers 200 with the model's defaults. A
validation failure is HTTP 200 with result `failed`. Under `no_log` a failure says nothing, so
`opnsense_failures` reports a safe subset, never the arguments or a message that may quote a value.
A select field reads back as a map, and a multi-valued one in OPNsense's own order and separator, so
compare as sets. A key named `get` or `update` is dict's method to Jinja. Nothing is pruned.

`trust` and `ipsec` need OPNsense 25.7 or later (the remote's `cacerts`); an older box is refused
before any write (`tasks/probe.yml`). Without a site CA both are inactive, reported, and the
box's own IPsec is left alone. `trust` imports the site CA as an authority and gives the
IKEv2 server its certificate: the box makes the key and a request (`external`), the site CA signs
it on the controller (`fundament.core.site_ca_sign`), the box takes it back (`import_csr`). The key
never leaves the appliance; renewal is the next run inside `_cert_renew_days`. A trust item's
`refid` is derived like its uuid, so IPsec names it unread. `ipsec` writes one IKEv2 connection
(pools, local by the server certificate, remote by the site CA, one child), switches the service on
through the connections controller (the settings `enabled` ignores a write) and reconfigures once.
