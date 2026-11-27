# netbird_inventory

Classifies what a NetBird account holds against what the model derives (`fundament_model.mesh`)
and writes the report, `mesh-inventory.md` and `.json`, into the run's output directory. The
playbook `fundament.network.mesh_inventory` reads the account first with the module
`netbird_info` (GET only) and the provider's token slot, then binds this role.

Inputs: `meta/argument_specs.yml`. Required: `_provider`, `_api`, `_found`, `_wanted`, `_output`.

API: the NetBird REST API as documented at <https://docs.netbird.io/api> (OpenAPI "NetBird REST
API" 0.0.1: accounts, groups, peers, networks with routers and resources, routes, policies,
dns/nameservers, dns/settings, setup-keys, posture-checks); `module_utils/netbird.py` names each
endpoint. None of these lists paginates.

Traps: identity is the `fundament:` name; a hand-made object matches by function, and the
report names the derived one it corresponds to. Sources are not compared: the model names no
source group yet. A setup key's `key` arrives masked and is dropped as it is read. A redirect
is refused, it would carry the token. A management without the Networks API answers 404, which
the report notes. The template's `dest` is computed (the run's output directory): the role
surface's apt rule is excepted for it, and its tasks run with `diff: false`.
