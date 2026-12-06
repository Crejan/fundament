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
  fails with ssh's `Host key verification failed`: a session pins the half and the carried line and
  has no `--rekey` of its own. Once the converge installed the slot key, `fundament ssh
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
- The converge never deletes what it no longer derives: the old host's reservations, names and
  rules stay on the appliance until removed there by hand ([../enroll.md#adopt](../enroll.md#adopt),
  traps). Its refs stay in the store; `fundament secret check` lists them as orphans, and the
  operator removes them with `rm`.

## Who does what

- **Agent:** the file edits, the checks, the commit, the operator's list.
- **Operator:** the plays, the boot, the imports, the out-of-band key check, the directory steps,
  the converge with `--rekey`, any `fundament ssh` to the host.

## Concept page

[../enroll.md#intake](../enroll.md#intake); host keys:
[../model/inventory.md#host-keys](../model/inventory.md#host-keys); parked hosts:
[../model/inventory.md#parked-hosts](../model/inventory.md#parked-hosts).
