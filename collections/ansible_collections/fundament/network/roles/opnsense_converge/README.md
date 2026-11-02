# opnsense_converge

Writes an OPNsense appliance over its MVC API from the model. Runs in
`playbooks/opnsense_converge.yml`, `--check` first; the run reports a plan for every area.

Inputs: bound items, settings, patches and subnets (`fundament_model.opnsense`), the URL, the API
pair, `disposable`; per host `opnsense_converge_areas`, `_delegate`, `_validate_certs`,
`_seed_prefix`; given with `-e`: `_target_confirmed`, `_takeover`.

Traps: `setBase` is an upsert that takes a caller's uuid, so identity is derived and `add<Item>` is
never called; a changed seed writes a second item. The uuid is v4-shaped because `isUUID` rejects
anything else. An item must carry a description: a miss answers 200 with the model's defaults. A
validation failure is HTTP 200 with result `failed`. Under `no_log` a failure says nothing, so
`opnsense_failures` reports a safe subset, never the arguments or a message that may quote a value.
A select field reads back as a map, and a multi-valued one in OPNsense's own order and separator, so
compare as sets. A key named `get` or `update` is dict's method to Jinja. Nothing is pruned.
