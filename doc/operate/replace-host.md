# Replace or reinstall a host

*Task.*

Three cases: the same machine reinstalled; new hardware under the same name; a new host taking
over from one that leaves.

## Reinstall the same machine

No site file changes. The operator runs, for a machine with a boot service
([../enroll.md#the-chain](../enroll.md#the-chain), steps 6 to 9):

```
fundament play enroll.pxe_install -e host=<host>
fundament boot <host> --to pxe
fundament play enroll.enroll -e host=<host>
fundament converge --limit <host> --check
fundament converge --limit <host>
```

- **The disk.** The install wipes the largest disk of the machine, which on a host whose data disk
  is larger than its system disk is the data disk
  ([../enroll.md#pxe_server](../enroll.md#pxe_server)): look at `lsblk` in rescue first.
- **Host key.** The reinstalled host presents a new key; the run accepts only the committed half
  or the line it carried, so the probe refuses it with exit 3 and both fingerprints. Check the new
  key out of band (on the console: `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`), then
  converge with `--rekey`, which accepts that one host's presented key for this run only:

  ```
  fundament converge --limit <host> --rekey <host>
  ```

  The converge installs the slot key (`fundament.linux.ssh_host_key`), so the committed half is
  true again and nothing is committed; the next run accepts the half only
  ([../converge/index.md#host-keys](../converge/index.md#host-keys)). A site that would rather
  keep the reinstalled host's own key adopts it into the slot instead (`fundament secret put
  host/<host>/ssh-host-key --from-file <key file> --replace`, commit the half); the converge
  then finds it in place, and on a directory site the directory server's converge puts the new
  half into the host's entry. On a host that runs a service for agents a new host key is something
  the persons see: a `pledge` whose settings list the host with its old key refuses its requests
  and `pledge status` shows it, until the person changes or removes the line
  ([../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services](../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services)).
- **`fundament ssh` after the reinstall.** Until the `--rekey` converge ran, a session to the host
  fails with ssh's `Host key verification failed`: a session pins the half and the carried line.
  To read a fact from the host before that converge (the interface's name, a device), check the
  fingerprint out of band and run `fundament ssh --rekey <host> <host> -- <command>`: the key the
  host presents is accepted for that session only. Once the converge installed the slot key, `fundament ssh
  <host>` works again with no `ssh-keygen -R` anywhere
  ([../converge/index.md#fundament-ssh](../converge/index.md#fundament-ssh)).
- **A realm member** keeps its directory entry with the old keytab, which is never re-armed:
  `ipa host-disable <fqdn>` on the directory, converge the directory (it arms the entry again),
  then converge the host, which joins
  ([../linux.md#arming-and-re-arming-a-host-entry](../linux.md#arming-and-re-arming-a-host-entry)).
- **An encrypted host:** `enroll` replaces the install passphrase with the host's
  `disk-passphrase` ([../linux.md#disk_encryption](../linux.md#disk_encryption)).

## New hardware, same name

- `hosts/<host>.yml`: the new MACs in `interfaces`, `hardware` where the board differs, `serial`
  and `board_serial`. `adopt` plans only a free name, so this is by hand
  ([../enroll.md#adopt](../enroll.md#adopt)).
- `attachments/<segment>.yml`: each row's `mac` where it has one.
- The BMC's login record: `fundament secret put host/<host>/bmc-login --from-file <file>
  --replace` (operator).
- Then the DHCP step, `enroll.bmc_setup` and the reinstall above.

## A new host takes over

- Add the new host ([add-host.md](add-host.md)); move every `provided_by: {host: <old>}` in
  `services.yml` to it.
- The old host: `fundament names park <old> --apply` keeps it in the model, never
  converged and not free; or delete its file and its attachment rows, then
  `fundament names retire <old> --went-to <where> --apply`
  ([../enroll.md#names](../enroll.md#names)).
- `fundament check`, `fundament flows`, `--apply`, commit.
- What the old host leaves on other hosts and in the store is listed below: most of it the next
  converge of its holder removes, the rest stays until removed by hand. Its refs stay in the
  store; `fundament secret check` lists them as orphans, and the operator removes them with `rm`.

## What a departed host leaves behind

`fundament names departed <old> [--from <rev>]` prints the items below for a host that has left
the model, each with where it lies and what removes it, and changes nothing
([../enroll.md#names](../enroll.md#names)). For a ufw rule, a directory entry and a known_hosts
line it also says whether a new host that takes the address inherits it: the ufw rule yes, the
others no. A cloud node's `delete_cloud_vm` reads the host's placement from the model, so it runs
before the host's file is removed, not after. It deletes the instance and withdraws the host's
dynamic public names. An instance deleted in the provider's console alone leaves those names in the
zone, pointing at an address the provider may give to another customer, until this play ran: run it
for such a host too, it finds no instance and withdraws the names.

The model refuses a site in which anything still names the host (a service's `provided_by`, a
flow, a WireGuard peer, a placement, a dataset mount), so the edit that removes it also removes
every reference, and what the other hosts derive for it disappears from their inputs at once. Then
a converge of the holder either rewrites what it holds whole, or only adds. Read from the roles at
the landed `agent/main`; the appliance row also by rendering the fixture site with and without a
host and comparing the derived items.

Gone with the converge of its holder, because the role writes the whole file or corrects the list:

| What | Held by | How |
|---|---|---|
| Scrape target and its rule pack | the metrics server | `prometheus.yml` and `rules/*.yml` are templates; a pack no longer active is deleted |
| Export to the host | an NFS server | `/etc/exports` is a template |
| A peer of a tunnel | the other end of a WireGuard interface | `wg.conf` is a template, a changed file restarts the tunnel ([../network.md](../network.md)) |
| The host in a backup job's guest list | the Proxmox node holding the job | `vzdump_job_plan` corrects the job |
| Known-hosts line of the backup, `place` and `vuln_scan` roles | the backup client, the workstation, the vulnerability scan host | the file is a template |
| The host's scan inventory | the vulnerability scan host | the directory of a host no longer scanned is deleted |
| A WireGuard peer replayed at run time | a cloud node's anchor | `node_anchor` removes the peers its own state file lists |

Stays until removed by hand or by an explicit input:

| What | Held by | Why it stays |
|---|---|---|
| DHCP reservation, Unbound override per live name, NAT and forwards derived for the host | the appliance | `opnsense_plan` only creates and updates; nothing is pruned ([../enroll.md#adopt](../enroll.md#adopt), traps) |
| Filter rules and aliases derived for the host | the appliance | a marked one the model no longer derives is deleted only with `-e opnsense_converge_delete_confirmed=<digest>` taken from a `--check` run; an unmarked one is listed as `unmarked found` and stays ([appliance-takeover.md](appliance-takeover.md)) |
| The host's entry and its hostgroup memberships | the directory | binds only add; `ipa host-del` and `ipa hostgroup-remove-member` by hand ([../identity.md](../identity.md)) |
| The host's key line in `/root/.ssh/known_hosts` | a Proxmox cluster node | the `known_hosts` module only adds |
| The host's records in a public DNS zone | the cloud DNS provider | a record that vanishes from the model stays until the site lists it under `remove` in `dns-records.yml` (and the public-dns provider sets `deletes: true`); nothing derives that row from a host leaving |
| The container or VM of a guest | its node | the guest roles loop over the modelled guests only and destroy nothing |
| The instance and its volumes of a cloud node | the cloud provider | `fundament.cloud.delete_cloud_vm` deletes them and is run on purpose |
| The dynamic public names of a cloud node | the public DNS zone | `fundament.cloud.delete_cloud_vm` withdraws them, also where the provider holds no instance any more |
| A mesh peer, setup key or group of a NetBird account | the mesh provider | `mesh_inventory` only reads the account and reports what the model does not derive |

The `--check` of the appliance lists a marked filter rule or alias it no longer derives as
`delete`, with the digest that confirms it; an item of another kind is not listed, so no plan
shows it before the removal. Not looked at: the appliance's rules and aliases
derived from a flow that named the host (the fixture hosts that carry such a flow cannot be
removed without removing the flow too), and the roles of other collections than those named.

## Who does what

- **Agent:** the file edits, the checks, the commit, the operator's list.
- **Operator:** the plays, the boot, the imports, the out-of-band key check, the directory steps,
  the converge with `--rekey`, any `fundament ssh` to the host.

## Concept page

[../enroll.md#intake](../enroll.md#intake); host keys:
[../model/inventory.md#host-keys](../model/inventory.md#host-keys); parked hosts:
[../model/inventory.md#parked-hosts](../model/inventory.md#parked-hosts).
