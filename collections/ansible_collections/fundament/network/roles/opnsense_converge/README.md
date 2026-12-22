# opnsense_converge

Writes an OPNsense appliance over its MVC API from the model. Runs in
`playbooks/opnsense_converge.yml`, `--check` first; the run reports a plan for every area.

Every run, `--check` included, first reports the appliance's firmware status in one line
(`tasks/firmware.yml`): `GET /api/core/firmware/status`, which reads the appliance's last check
and starts none; current, update or upgrade pending, or unknown with the reason
(`plugins/filter/opnsense_firmware.py`). A failed, refused or stale read never reads as current;
the check runs on the appliance's own cron job "Firmware update check", set by hand.

Before its first write and after its last the run keeps the box's configuration in the store
(`tasks/snapshot.yml`, `GET /api/core/backup/download/this`), written only where it differs;
without the first it writes nothing. The API user needs "Diagnostics: Configuration History"
unless it holds every privilege.

After the policy a delivered box takes the subscription key its slot holds, with mirror and type
(`tasks/subscription.yml`); no update is started, and over an empty slot the run warns. As its last
write it compares root's password slot with root's hash in the box's configuration and writes the
password where they differ (`tasks/root_password.yml`): bcrypt and SHA-512 crypt are verified, any
other value is written and said; refused before the write where the value could shut root out, the
box is older than 26.1 or the API user lacks "System: Access: Users"; root's account is read back
after a write, no login is tried.

Inputs: bound items, settings, patches and subnets (`fundament_model.opnsense`), the URL, the API
pair, `disposable`, the site's time zone, a delivered box's subscription and root password slots, the
snapshot slot; per host `opnsense_converge_areas`, `_delegate`, `_validate_certs`,
`_seed_prefix`, `_sequence_base`, `_firmware_mirror`; by level `_cert_days`, `_cert_renew_days`; given with `-e`:
`_target_confirmed`, `_takeover`, `_delete_confirmed`, `_delete_way_in`, `_owner` (one host's reservations and names alone, the
intake's DHCP step; settings and patches stay untouched).

Order: the derived filter rules, source NAT and port forwards hold sequences `_sequence_base` + 1
to + N (default 1000) in the model's order, compared like any field. A hand-made rule sits ahead
of the derived block below the base, after it above the block.

Traps: `setBase` is an upsert that takes a caller's uuid, so identity is derived and `add<Item>` is
never called; a changed seed writes a second item. The uuid is v4-shaped because `isUUID` rejects
anything else. An item must carry a description: a miss answers 200 with the model's defaults. A
validation failure is HTTP 200 with result `failed`. Under `no_log` a failed task's result is
censored, so `opnsense_failures` reports a safe subset, never the arguments or a message that may
quote a value. The censoring does not cover everything: ansible-core 2.19 and later keep the
module's error text of a failed `no_log` task (`doc/converge/index.md`, "Secrets are never logged").
A select field reads back as a map, and a multi-valued one in OPNsense's own order and separator, so
compare as sets. A key named `get` or `update` is dict's method to Jinja. Nothing is pruned but
the marked filter rules and aliases below.

Delete pass (`tasks/delete_plan.yml`, `tasks/delete.yml`, `plugins/filter/opnsense_delete.py`): every
run searches the rules and aliases it owns and reports per area `write N`, each `delete`, `unmarked
found`, `kept` and `refused` item and one digest of the delete set. The set is the items whose
description starts with the tag that the model no longer derives, less unmarked, automatic and legacy
rules, an alias something that remains names, and a marked pass to the box itself on its SSH or GUI
port (the way in; named by uuid in `_delete_way_in`). `-e opnsense_converge_delete_confirmed=<digest>`
deletes it after every write and apply, rules before aliases, and is refused before the first write
where the run's own digest differs; without it nothing is deleted. A narrowed run and a seed prefix
under the default tag delete nothing. The `before` snapshot is the undo. Traps: the rule search lists
legacy and automatic rules beside the model's; the box refuses an alias a NAT rule of an area not
owned still names, which stops the run after its rule deletes.

`outbound` and `forward` need OPNsense 26.1 or later (`tasks/probe_nat.yml`). Source NAT in the
default `automatic` mode ignores a written rule, so the `source_nat` root goes to `hybrid`. A
forward is `pass`: no filter rule beside it. Its source and destination are containers, written
nested from dotted fields. The box's automatic NAT rules show in a search and are never foreign.
A forward onto the box's own address is its own port remap and takes no source NAT; a pass into
the WireGuard star from a prefix the spokes do not route back is masqueraded on the tunnel.
A forward on a list of segments is one port forward per segment, on its interface (an IPsec
pool's on `enc0`), all to the same address.
A Kea subnet that stands by a derived one's prefix is adopted under its uuid (Kea refuses a second
subnet of one prefix), its reservations kept; the first rewrite is a takeover.

`wireguard` (in no default) writes the model's WireGuard interfaces of the box as instances and their
peers, peers first, and the service's switch (`wg_general`); one reconfigure ends the items. The private key
is the interface's slot, put into the item at run time under `no_log` and shown nowhere (a changed key is
`privkey changes`); a hand-made instance of a derived one's name or number, or a peer of its name or key at
its endpoint, stops the run and is never taken over. An instance that stands and changes is rewritten with
its routes on, which registers its interface again; `tasks/wireguard_guard.yml` names it in the plan and
writes it only for `opnsense_converge_tunnel_bounce` (with `-e`). The `instance` number is written from the
interface's name (`wg<n>`); the instance's `peers` and the peer's `tunneladdress` read back as maps and are
compared as sets.

`trust` and `ipsec` need OPNsense 25.7 or later (the remote's `cacerts`); an older box is refused
before any write (`tasks/probe.yml`). A box that keeps its own IPsec leaves both out of its
areas. `trust` imports the site CA as an authority, on a box that takes persons over IKEv2 also
the VPN CA and the online signer's, and gives the
IKEv2 server its certificate: the box makes the key and a request (`external`), the site CA signs
it on the controller (`fundament.core.site_ca_sign`), the box takes it back (`import_csr`). The key
never leaves the appliance; renewal is the next run inside `_cert_renew_days`. A trust item's
`refid` is derived like its uuid, so IPsec names it unread. `ipsec` writes an IKEv2 connection
per vpn segment with members (its pool, local by the server certificate, remote a certificate
under the VPN CA naming the segment's identity, one child), switches the service on
through the connections controller (the settings `enabled` ignores a write) and reconfigures once.
