# Converge the mesh account

*Task.*

Bring the mesh provider's account to what the model derives: the groups of the routing peers,
the networks with their routers and resources, one policy per allow flow from the mesh, the
nameserver groups. Only objects the product marks as its own (a `fundament:` name that says so
in its description) are written or deleted; a hand-made object is left alone, and the first run
takes nothing over. This is step 3 of the mesh's management
([../network.md#the-converge](../network.md#the-converge)). The run is the operator's: it
writes the account with an admin token.

## Files

- `site.yml` `providers.<mesh>`: `prefix` (the account's range, which the run compares with the
  account's and refuses on a difference), `members` (the name of the account's group of the
  operator's devices, which the product never makes or writes) and, as for the inventory,
  `driver`, `management`, `api`.
- `policy.yml`: the flows whose `from` is `{mesh: <mesh>}`, and a publication's
  `auth: {network: {mesh: [<mesh>]}}`. A foreign row that stood for the mesh is deleted.
- The store: `site/provider/<mesh>/token`, as for the inventory.

## Commands

The agent prepares the site and writes the operator's commands out; it runs none of them.

| Step | Who | Command | Expect |
|---|---|---|---|
| Check | agent | `fundament check` | loads; the mesh source and the provider's `prefix` and `members` are accepted |
| Plan | operator | `fundament play network.mesh_converge --check` (`-e mesh_provider=<name>` on a site with several) | one line `mesh <mesh>: N to create, N to update, N to delete, N unchanged, N hand-made left alone`, then a line per step, the hand-made objects left alone, notes, and `REFUSED:` lines where the account does not allow the run; nothing is written |
| Converge | operator | `fundament play network.mesh_converge` | the same plan, then the writes; the play fails with a refusal before the first write |
| Again | operator | `fundament play network.mesh_converge --check` | `0 to create, 0 to update, 0 to delete`: nothing to do |

A refusal names its cause: `a hand-made object of this name stands`, an object of a derived name
that is not marked (rename or remove it in the management's UI); `no group named <members>`, the
operator's group is not in the account; `the account's range is ...`, the provider's `prefix`
differs from the account's; `no Networks API`, a management too old; `still held by ...`, a group
to be deleted that a hand-made object names; `HTTP 401` or `403`, the token was refused (renew
it, `put --replace`). A run that stops halfway leaves correct marked objects and the next run
completes it.

## Hand check

Only a person sees that the mesh now works as the model says; the guest has no account. At the
first real run on a site: from a device in the `members` group, a host name of a routed segment
resolves and SSH to a house host opens; from a peer outside the group, neither answers. Record the
property, the date, the commit, the site and the result.

## Who does what

- **Operator:** the plan, the real run, the hand check, and the decision about each hand-made
  object the plan leaves alone (the review, [review-mesh.md](review-mesh.md)).
- **Agent:** prepares the site's files and the commands; never reads the token.

## Concept page

[../network.md#the-converge](../network.md#the-converge).

## Not needed

The takeover of a hand-made object (step 4), the vendor's deprecated routes (a routing network
replaces them), an exit node, the setup key (made by hand, [../network.md#the-mesh-peer](../network.md#the-mesh-peer)).
