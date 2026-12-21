# Add a host of an existing class

*Task.*

A new machine, guest or device that does what a host already in the site does. The class
exists; nothing in the catalogue changes. A new class is [build-site.md](build-site.md).

## Files

- `hosts/<host>.yml`. Copy a sibling of the same class and change what is the host's own:
  `interfaces` (each MAC, quoted), `names`, `hardware` where the board differs, for a guest
  `placement` (`parent`, a `vmid` unique in the site). Keep `kind`, `classes` and, where it has
  one, `os`. Fields:
  [../../model/README.md#hostshostyml](../../model/README.md#hostshostyml).
- `os`: a key of the OS table, on a host with the class `managed` (every converged class implies
  it) that is to run another OS than `site.yml` `default_os`, or on every such host of a site
  without one ([../model/hosts.md#the-operating-system](../model/hosts.md#the-operating-system)).
  A managed guest takes the image of its OS from `virt.yml`.
- `attachments/<segment>.yml`: one row per segment the host is on, `index -> {owner, interface?}`,
  at a free index; a row on a segment with a pool needs a `mac` unless it is `static`
  ([../../model/README.md#attachmentssegmentyml](../../model/README.md#attachmentssegmentyml)).
- `names.yml`: nothing to edit. `fundament names next` gives the first free name of
  the default pool; a host file puts its name in use.
- `services.yml`: only where the sibling is named in a service's `provided_by: {host: ...}`; a
  service provided by `{class: ...}` takes the new host by its class.

A machine with a BMC enters by intake instead of a hand-written file: the operator runs
`fundament discover` and `fundament adopt --class <class> [--apply]`, which writes the host
file, its two attachment rows and the BMC login
([../enroll.md#the-chain](../enroll.md#the-chain), steps 2 to 4). The agent then reviews and
commits what adopt wrote.

## Commands

| Command | Expect |
|---|---|
| `fundament check` | the new host loads. A `finding: <host>: the controller reaches no ssh endpoint on it ...` means no flow admits the controller ([../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts)); a refused input names the role and option ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs)). The lock finding `policy.lock: N rules added ...` is expected: the host's derived flows and the flows to its classes are new. For a managed host with no committed `ssh-host-key.pub`, a finding names the command that writes it ([../model/findings.md#finding-host-key-half-missing](../model/findings.md#finding-host-key-half-missing)) |
| `fundament flows` | `+` lines for the new host's rules and for providers whose sources widened; review, then `--apply` |
| `fundament secret slots` | new `host/<host>/...` slots: `ssh-host-key` (`gate=generate`), `join-password` on a realm member, `disk-passphrase` for an encrypted class, `bmc-login` (`gate=stop`) with a BMC row |
| `fundament doc` | `hosts/<host>.md`: roles in converge order, flows in and out |

## Who does what

- **Agent:** the files above, the three commands, the commit with `policy.lock`. The operator's
  list: each `gate=stop` slot of the host to import with its source; the install steps where the
  host is new hardware; the converge.
- **Operator:** imports, then for a machine the intake chain from the DHCP step on
  (`network.opnsense_converge` narrowed to the host, `enroll.bmc_setup`, `enroll.pxe_install`,
  `fundament boot`, `enroll.enroll`: [../enroll.md#the-chain](../enroll.md#the-chain)), for a
  guest the converge of its node; then
  `fundament converge --limit <host> --check`, then without `--check`. A limit adds the
  host's hubs unless `--no-hubs` ([../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs)).
- **The host key.** The first converge finds no public half for the host and trusts its key on
  first use (report: `first-use`); its secret gate generates `host/<host>/ssh-host-key` and writes
  `public/host/<host>/ssh-host-key.pub`. Commit that file: the next run is refused until it is.
  The next converge accepts the key it carried for the host (`carried-pre-delivery`, listed as
  `host key delivery pending`) and installs the slot key (`fundament.linux.ssh_host_key`); from
  the run after, the host presents its half (`half`) and the carried line is dropped. People who
  reached the host by hand see its key change once
  ([../converge/index.md#host-keys](../converge/index.md#host-keys)). A machine, a VM and a PXE
  install take this path.
- **The host key of a container guest.** Before its node's run creates it: `fundament secret
  init host/<host>/ssh-host-key`, commit `public/host/<host>/ssh-host-key.pub`. The node's
  run then gives the new container its slot key ([../virt.md#lxc_container](../virt.md#lxc_container));
  its first converge reads `half` (`unprobed` when it shares the node's run), with no first use
  and no `--rekey`. The node's run never makes the guest's key: a container created before its
  half was committed is born with its own key and takes the path above, and where the half was
  committed before its first contact, the probe refuses it once (check the fingerprint, then
  `--rekey <host>`).
- **A realm member** needs the directory converged first: it arms the host's entry
  ([../linux.md#arming-and-re-arming-a-host-entry](../linux.md#arming-and-re-arming-a-host-entry)).

## Concept page

[../model/hosts.md](../model/hosts.md); classes: [../model/catalogue.md#blocks-and-the-active-rule](../model/catalogue.md#blocks-and-the-active-rule);
host keys: [../model/inventory.md#host-keys](../model/inventory.md#host-keys).

## Not needed

The profile table and parameter levels (the class brings them), `policy.yml` unless the host needs
a flow its class does not get, the store's internals.
