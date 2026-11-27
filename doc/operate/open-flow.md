# Open a flow

*Task.*

Let a source reach a target the model does not already admit: a declared row in `policy.yml`.
Most flows a service needs the model derives; look at them first.

## Files

- `policy.yml` `flows`: `name -> {from, to, action, log?, order?, description?, category?, at?,
  ports?}`. `from` a source group, `{segment}`, `{host}`, `{host, segment}`, `{foreign}` or
  `{portal}`; `to` `{service, hosts?, endpoints?, segments?}`, `{segment}`, `internet`,
  `{foreign}`, `{interface: {host, name}}`, `{multicast}` or `{fqdn}`; `action` `allow`, `deny`
  or `reject`. Fields: [../../model/README.md#policyyml](../../model/README.md#policyyml);
  targets: [../model/policy.md#targets](../model/policy.md#targets).
- `policy.yml` `groups` where the source is a new set of segments or hosts.
- `policy.lock`, rewritten by `fundament flows --apply`, committed with the row.

Before writing a row:

- `fundament doc SITE` lists every implicit flow on `flows/implicit.md` with its kind, mode and
  state. A derived flow of a kind in `check` or `manual` mode is not applied; its proposed row is
  in `policy.proposed.yml`, and `fundament flows --site SITE --accept <name>` moves it into
  `policy.yml` with its comment ([../model/policy.md#proposed-rows](../model/policy.md#proposed-rows)).
- A declared allow that holds a derived flow takes its place; to drop one derived flow, name it in
  `implicit_off` ([../model/policy.md#policy-modes](../model/policy.md#policy-modes)).
- A row renders on the appliance and on each host it reaches; `at: [router]` or `at: [host]` keeps
  it to one ([../model/policy.md#where-a-flow-renders](../model/policy.md#where-a-flow-renders)).

## Commands

| Command | Expect |
|---|---|
| `fundament check SITE` | loads; the lock finding `policy.lock: N rules added, M removed, K sources changed` |
| `fundament flows --site SITE` | `host <host> allow ... flow <name> explicit` lines for each host firewall the row reaches, `router <appliance> ...` lines where it crosses the appliance; exit 1 while they differ |
| `fundament flows --site SITE --apply` | `written: policy.lock`; commit it with the row |
| `fundament doc SITE` | `flows/` and `firewall/`: the appliance's plan and each host's inbound set |

## Who does what

- **Agent:** the row, the checks, the commit with the lock; the operator's list of which runs
  apply it.
- **Operator,** per kind of `policy.lock` line:
  - `host <name> ...`: the host firewall, the role `fundament.linux.ufw_base` in phase `harden` of
    the `base` profile. `fundament converge SITE --limit <host> --check`, then the real run;
    `--tags fundament.linux.ufw_base` narrows the run to that role. On a Proxmox node it is
    `fundament.virt.proxmox_firewall` in phase `harden` of the `hypervisor` profile, which
    applies nothing until the site switches the node on ([switch-node-firewall.md](switch-node-firewall.md)).
  - `router`, `snat`, `dnat <appliance> ...`: the appliance converges only by playbook, never in a
    converge ([../network.md#the-appliance](../network.md#the-appliance)):
    `fundament play SITE network.opnsense_converge -e fundament_firewall=<appliance> --check`,
    then without `--check`. A box that is not `disposable` also needs
    `-e opnsense_converge_target_confirmed=<appliance>`.
  - A provider firewall in front of a cloud VM: the product applies no rule there; no driver
    reads `provider_ingress` ([../model/cloud.md#what-a-site-provides](../model/cloud.md#what-a-site-provides)).

## Concept page

[../model/policy.md](../model/policy.md): derived flows, policy modes, `policy.lock`.

## Not needed

NAT, Aerleon, the DHCP flow, unless the row touches them.
