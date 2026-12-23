# Take over an appliance with a hand-made rule set

*Task.*

An OPNsense appliance already in service, configured by hand, that the site's model is to write
from now on. The site's generated `operations.md` lists the appliance's plays; this page is what
to know before running them. A router VM the product builds is [first-install.md](first-install.md#the-appliance).

## What the converge does to a box

`fundament play network.opnsense_converge -e fundament_firewall=<fw>` runs
`fundament.network.opnsense_converge` over the box's API ([../network.md#the-appliance](../network.md#the-appliance)):

- It writes each derived item under a uuid derived from a seed, with the tag `[fundament]` in its
  description (`opnsense_converge_tag`), per area of `opnsense_converge_areas` (default every
  area: `alias`, `rule`, `outbound`, `forward`, `host`, `unbound_forward`, `subnet4`,
  `reservation`, `unbound_general`, `kea_general`, `trust`, `ipsec`). `wireguard` is an area too, in no
  default (add it to `opnsense_converge_areas` when the box's tunnels are to be the model's). An area with
  nothing derived is skipped, never emptied.
- It keeps the box's whole configuration in the secret store before its first write and after
  its last, and writes nothing without the first
  ([../network.md#the-configuration-snapshot](../network.md#the-configuration-snapshot)).
- It deletes nothing of the areas it derives except the marked filter rules and aliases the model
  no longer derives, and those only with the digest a `--check` run printed (below); an item of
  another area the model no longer derives stays on the box.
- It reads the hand-made items of six areas (`reservation`, `host`, `unbound_forward`, `subnet4`,
  `outbound`, `forward`) and reports each on a line: `takeover <area> <uuid> <label> -> <item>`
  where a hand-made item holds what a derived one claims (a reservation's MAC or address, an
  override's name, a forwarded domain, a subnet's prefix, a source NAT of one source on one
  interface, a port forward of one port on one interface), `adopt ...` for a hand-made Kea subnet
  of a derived prefix (kept under its own uuid and rewritten in place), `foreign, left alone: ...`
  for the rest (`opnsense_foreign`, `filter/opnsense.py`).
- Hand-made filter rules and aliases are reported (`unmarked found`) and never removed; so are the
  box's automatic rules, counted. The derived rules
  hold sequences `opnsense_converge_sequence_base` + 1 to + N (default base 1000); a hand-made
  rule below the base is evaluated before them, one above after them.
- With `outbound` it sets source NAT to `hybrid`: the box's automatic rules stay, after the
  model's.
- Last, it sets root's password from the slot where root's hash on the box is not that password's.

## Before the first write

- **The model:** `hosts/<fw>.yml` with the class `firewall`, its interfaces with the box's real
  keys, `attachments/` rows; `disposable` stays false for a box in service.
- **The API pair:** the box's own, made in its web interface for an API user, imported into
  `host/<fw>/api-key` and `host/<fw>/api-secret` with `fundament secret put <ref>
  --from-file <file>` (a play has no secret gate). Besides the privileges of the areas the API
  user needs, unless it holds every privilege, "System: Access: Users" for root's password and
  "Diagnostics: Configuration History" for the snapshot: without the second the run, `--check`
  included, stops there. `host/<fw>/root-password-hash` is the bootstrap's, not the converge's.
- **Root's password:** a converge holds it at `host/<fw>/root-password`, which the operator
  fills with the password itself; one set by hand does not outlive the next run
  ([../network.md#the-root-password](../network.md#the-root-password)). Before the first write:
  the configuration backup below, a session logged in at the web interface that stays open, and a
  way to the console.
- **The subscription key, where the box has a licence:** imported into
  `host/<fw>/firmware-subscription` the same way, and the vendor's business mirror stated as
  `opnsense_converge_firmware_mirror` in `hosts/<fw>.yml`; the converge writes both to the box
  after the policy and starts no update ([../network.md#the-subscription-key](../network.md#the-subscription-key)).
- **The box's host key:** an appliance with a `login` is a play target; its host-key slot
  (`gate=stop` in `fundament secret slots`) holds the box's public key lines, imported after
  an out-of-band check. Missing, the play scans the box, names fingerprint and ref, and exits 3
  ([../converge/index.md#host-keys](../converge/index.md#host-keys)).
- **A backup of the box:** the first run's snapshot is the configuration as it stood before the
  product wrote anything. A copy outside the secret store is the box's own configuration
  backup, by hand.
- **Narrowing (optional):** the per-host option `opnsense_converge_areas` names the areas the
  model owns. A staged takeover sets it in `hosts/<fw>.yml`, then widens it run by run:

  ```yaml
  params:
    fundament.network.opnsense_converge.opnsense_converge_areas: [host, reservation]
  ```

## The stages

| Stage | Command | Changes on the box |
|---|---|---|
| Plan | `fundament play network.opnsense_converge -e fundament_firewall=<fw> --check` | nothing: the searches run, every write is skipped; the report lists the plan per area, the `takeover`, `adopt` and `foreign, left alone` lines, the inactive areas. No confirmation needed |
| First write, no takeover lines | the same with `-e opnsense_converge_target_confirmed=<fw>` | the derived items of the owned areas written beside the hand-made ones; the areas reconfigured |
| First write past hand-made items | the same with `-e opnsense_converge_target_confirmed=<fw> -e opnsense_converge_takeover=true` | per derived item, each hand-made item in its way deleted, then the derived one written, one call at a time; a failing call stops the run before the next, with every earlier call written and nothing reconfigured yet |
| Widen | `opnsense_converge_areas` extended, commit, `--check`, then the write | the new areas as above |
| Stale rules and aliases | `--check`, read the `delete`, `refused` and `unmarked found` lines, then the write run with `-e opnsense_converge_target_confirmed=<fw> -e opnsense_converge_delete_confirmed=<digest>` | after every write and apply, the marked rules and aliases the model no longer derives, rules first, each area applied; nothing else, and nothing without the digest ([repin.md](repin.md#the-appliance-converge-deletes-the-filter-rules-and-aliases-the-model-no-longer-derives-by-a-digest)) |
| Hand-made rules | by hand in the box's web interface | delete or disable each hand-made rule the model's rules replace; the converge never does |
| Later runs | `--check`, then `-e opnsense_converge_target_confirmed=<fw>` | only what differs, and root's password where its hash differs from the slot's (refused before the write on a box older than 26.1) |

- The run refuses without the takeover flag while a `takeover` or `adopt` line stands: `N hand-made
  item(s) hold a row's MAC, address, name, prefix or NAT ... Run again with -e
  opnsense_converge_takeover=true, after a --check run has shown the steps`.
- The confirmation is the host's name, never `true`, and holds for that host only; a box with
  `disposable: true` needs none (`tasks/guard.yml`).
- `-e opnsense_converge_owner=<host>` narrows a run to one host's reservations and DNS
  overrides, settings and patches untouched: the intake's DHCP step
  ([../enroll.md#the-chain](../enroll.md#the-chain)), not a takeover stage.

## Backing out

The product has no rollback. A deleted hand-made item is gone from the box; a written derived
item stays until deleted by hand (its description carries `[fundament]`), except a marked
filter rule or alias the model stopped deriving, which the digest pass deletes. Narrowing
`opnsense_converge_areas` stops later writes to an area and removes nothing. A rule or alias a
confirmed run deleted is in the `before` snapshot of that run. Back out with the
box's own configuration history or backup, or a snapshot of the store
([restore.md](restore.md#the-appliances-configuration)), by hand.

## What the product does not do

- No restore of a snapshot into the box: by hand
  ([restore.md](restore.md#the-appliances-configuration)).
- No removal of hand-made filter rules and aliases (they are reported as `unmarked found` and
  stay), and no removal of a hand-made item that clashes with no derived one (`foreign, left
  alone`).
- No pruning of items other than marked filter rules and aliases that the model stopped
  deriving, and no rollback.
- No takeover of hand-made IPsec, trust or WireGuard items: a site keeping hand-made IPsec leaves both
  out of `opnsense_converge_areas`, and the box's own stay. A hand-made WireGuard instance or peer of a
  derived name, number or key stops the run (`--check` lists it); rename or remove it in the web
  interface, or leave `wireguard` out of the areas.

## Who does what

- **Agent:** the host file, its rows and the areas option, `fundament check`, `fundament flows`,
  the commit; the operator's list: the imports, the `--check` command, then the confirmed command,
  with or without the takeover flag as the `--check` report showed.
- **Operator:** the box's API user and backup, the imports, every play, reading the `--check`
  report, the hand-made rules.

## Concept page

[../network.md#the-appliance](../network.md#the-appliance); the flows it renders:
[../model/policy.md](../model/policy.md).
