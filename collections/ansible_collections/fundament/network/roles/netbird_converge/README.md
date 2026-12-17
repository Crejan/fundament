# netbird_converge

Brings a NetBird account to what the model derives (`fundament_model.mesh`): plans the creates,
updates and deletes of the objects the product marks as its own, prints the plan, applies it.
The playbook `fundament.network.mesh_converge` reads the account first with the module
`netbird_info` (GET only) and the provider's token slot, then binds this role. A check run
prints the plan and sends nothing.

Inputs: `meta/argument_specs.yml`. Required: `_provider`, `_api`, `_token`, `_found`, `_wanted`.

API: the NetBird REST API as documented at <https://docs.netbird.io/api> (OpenAPI "NetBird REST
API" 0.0.1: groups, networks with routers and resources, policies, dns/nameservers);
`module_utils/netbird.py` names each endpoint and the request body of each write.

Traps: identity is the `fundament:` name, and an object is the product's only where its
description (for a kind that has one) starts `fundament ` too: a hand-made object that borrows a
name is never written and is a refusal where the model derives that name. `netbird_apply` checks
every step against the account as read before its first write, whatever the plan says. PUT
replaces the whole object, so a group update sends its resources back with its peers. The mesh's
group of the operator's devices (`members`) is read and never made. A run stopped halfway leaves
correct marked objects; the next plan completes it. A write the API refuses does not hold the
deletes of policies and nameserver groups (they still run; the failure lists what was applied);
the other steps after it are not run. A peer is found by its name: the plan names the id and mesh
address of each peer a group takes, and refuses one that waits for approval. The token goes to an
https API base only. The token is a `no_log` input, in no message.
