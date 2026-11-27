# Review the mesh account

*Task.*

Read what the mesh provider's account holds (groups, networks, routes, peers, policies,
nameserver groups, DNS settings, setup keys, posture checks) and why, against what the model
derives, before the product manages any of it. Nothing is written to the account: the
inventory is step 1 of the mesh's management ([../network.md#the-meshs-management](../network.md#the-meshs-management)).
The run is the operator's: it reads the account with an admin token.

## Files

- `site.yml` `providers.<mesh>`: `driver: netbird`, `management`, and `api` only where the
  management's API is not at the `management` URL's origin (a provider with neither reads the
  vendor's hosted API).
- `policy.yml` `foreign`: the row of the mesh's prefix, the flows' source until the provider
  states it. The inventory takes the rows holding the account's range or a peer's address.
- The store: `site/provider/<mesh>/token` (`fundament secret SITE slots` lists it,
  `gate=stop`, `required=no`). No site file holds a token, an id or the report.

## Commands

The agent prepares the site and writes the operator's commands out; it runs none of them.

| Step | Who | Command | Expect |
|---|---|---|---|
| Check | agent | `fundament check SITE`, `fundament secret SITE slots` | loads; a `site/provider/<mesh>/token` line |
| Token | operator, in the mesh's admin UI | a service user with role admin, then a personal access token for it (365 days) | the token shown once; kept in a file outside every checkout |
| Store | operator | `fundament secret SITE put site/provider/<mesh>/token --from-file <file>`, then delete the file | the slot filled |
| Inventory | operator | `fundament play SITE network.mesh_inventory` (`-e mesh_provider=<name>` on a site with several) | one line `mesh <mesh>: N owned, N would change, N without a model fact, N derived and absent; <output>/mesh-inventory.md`; the run's report names the output directory |
| Read | operator, agent | `mesh-inventory.md` (and `.json`) in that directory | per kind each object, its class and the reason; `corresponds to` where a hand-made object holds what a derived one would |

A refusal names its cause: `refused: fundament play network.mesh_inventory is the operator's`
in an agent session; `HTTP 401` or `403`, the token was refused (renew it, `put --replace`); a
`404` on `/api/networks`, a management older than the Networks API, noted in the report; a
redirect, `api` names the API base.

## Who does what

- **Operator:** the token, the run, the reasons: for each `no-model-fact` and hand-made object,
  why it is there and whether it should stay.
- **Agent:** reads the report with the operator and records the outcome on the tracker: what
  comes from the model, what the model must gain (a site fact, a provider field), what stays by
  hand. It never asks for the token or the report's setup keys beyond name and expiry.

## Concept page

[../network.md#the-meshs-management](../network.md#the-meshs-management).

## Not needed

The NetBird API's write endpoints, the takeover, the peers' own client
([../network.md#the-mesh-peer](../network.md#the-mesh-peer)).
