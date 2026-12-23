# trial-host

A throwaway Debian 13 or Ubuntu (26.04, 24.04) machine in the guest, shaped like a provider's cloud image, to run a
site's play on before it runs on a real host. QEMU system emulation (the guest has no KVM),
started by your own account; root by ssh, a blank second disk (the data volume).

    T=tools/trial-host/trial_host.py
    python3 $T up --hostname hub --data-size 100G   # make it (first time), start, wait for ssh
    python3 $T up --os ubuntu-26.04 --hostname chat # Ubuntu 26.04 or 24.04 from Ubuntu's own cloud image
    python3 $T up --os ubuntu-24.04 --uefi          # a UEFI machine: Secure Boot on, the vendor keys
    python3 $T ssh [CMD ...]       # a shell on it, or one command
    python3 $T snapshot NAME       # stop, snapshot both disks, start (a name taken is replaced)
    python3 $T restore NAME        # stop, return both disks to NAME, start
    python3 $T stop | destroy | status

`up` leaves the snapshot `fresh`; `restore fresh` is a new machine in the time of a boot. State
lies under `~/.cache/gastown/trial-host/` (`TRIAL_HOST_HOME`), ssh on 127.0.0.1:2222
(`TRIAL_HOST_SSH_PORT`), `vm/ssh_config` names it `trial-host`. One machine per state directory: 16 GiB, 4 cpus.
A second machine beside it needs its own `TRIAL_HOST_HOME` and `TRIAL_HOST_SSH_PORT` in the environment of every call
(without them a call reaches the first machine), and its own store: a site's store key is its name and base domain.

## A site's run on it

    python3 $T install-product                      # this checkout's product, under the state only
    python3 $T site --from REPO [--commit agent/main] [--site-dir main]
    python3 $T store [--prefix host/]               # throwaway store, the generate slots filled
    python3 $T ldap-client HOST ...                 # throwaway records for a stop slot
    python3 $T inject-key                           # the site's automation key becomes root's
    python3 $T guest-proxy                          # the egress proxy for each running container's apt and environment
    python3 $T fundament converge --limit HOST --no-hubs --at HOST=192.0.2.10 --rekey HOST --check

`site` makes a new repository on `main` (no remote) from the tree of a commit (it refuses a name that exists: the store is bound to the repository's root commit; `--name` makes another); `fundament`
runs `fundament --other-release CMD --site <it> ...` and commits what the run wrote into the site,
the subject saying what wrote it. The store lies in the account's usual place, its remote under
the state. Every repository written is refused outside the state directory. The product's `ssh` is
a shim under the state (`shim/ssh`): the address `192.0.2.10` reaches the machine's port, nothing else changes. A host `--at` does not reach
(a machine, not a cloud VM) is dialled at its model address: `TRIAL_HOST_ADDRESS=<that address>` in the environment of the call.
`install-product` sets uv's tool and bin directories under the state: never `make install`.

    python3 $T ssh "sh -s -- 'KEY-LINE'" < tools/trial-host/offsite-standin.sh   # an off-site sftp account at 10.99.0.2

`offsite-standin.sh` stands in for a provider's sftp account (a second sshd in a network namespace, sftp only,
the account chrooted): the trial site states host `10.99.0.2` and, for the repository, the host key line the script
prints. A name a role dials that the machine cannot resolve (a hub's public name) is a line in its `/etc/hosts`.

## The restore run

    TRIAL_HOST_HOME=$HOME/.cache/gastown/trial-host-4 TRIAL_HOST_SSH_PORT=2225 \
        python3 tools/trial-host/restore_run.py

The check of the invariant
[a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded](../../invariants/a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded.md):
one command, PASS with one `record:` line or the first deviation (exit status 1). Both variables are
required. The state holds the snapshots `fresh`, `zulip-installed` (the chat server installed with
the role of the tree, its organisation and bots made, the off-site stand-in inside the machine)
and `installed-bare` (installed, nothing of its own, the stand-in up); the trial copy of the site
states `zulip_enable_push_and_agree_to_terms: false`, which the run never sets. The run works on
restores of the snapshots and takes none, and no part of it is by hand.

It needs 40 GiB free under the state and 12 GiB of memory, refuses where a machine of the state
runs, where a snapshot is missing, where the trial copy states another push value, and where the
state's proxy lets `push.zulipchat.com` through. Then: the product of the tree under the state
(`install-product`); on `zulip-installed` a marker (a channel with a name made for the run) that only
the dump brings back, the backup unit, the repository carried out; on `installed-bare` the repository
carried in, the backup unit failing and naming the guard file, ONE converge, then the marker, the
organisation (its id and creation time) and the bots of the dump, no `fundament: made` in the
converge's output, the guard file, the same snapshots in the repository as carried in (no seed),
the first backup (one new snapshot, holding the marker). The machine is stopped, the scratch removed
and the state's snapshots compared on every way out, a Ctrl-C included.

`restore-run/` under the state holds, per run, a log of its steps and the converge's output. They
carry the trial copy's names and stay there. About 35 minutes of machine time (32 measured): three boots of about
three minutes, the converge about 25.

## What verifies it, and its way out

- Ubuntu: Ubuntu's own cloud image (`cloud-images.ubuntu.com/releases/<number>/release/`), which is what a
  provider's Ubuntu image is made from, so nothing of it is reshaped but the file `image-manages-hosts.cfg`.
  The chain starts in Debian's archive: `ubuntu-keyring` (apt checks the signed Release files) holds the
  key `ubuntu-cloudimage-keyring.gpg`, `gpgv` checks the signature over `SHA256SUMS`, `sha256sum` the file;
  the image lies at its name only after all three held (`verify_image`, and its test). The seed is a
  NoCloud ISO labelled `cidata` that bsdtar makes (the root key, the proxy, `eth0` named by the fixed MAC),
  attached at every start. Ubuntu keeps its own defaults: netplan, systemd-networkd and systemd-resolved,
  its apt sources and kernel. On a BIOS machine a role that needs EFI variables (`mokutil`) stops: use `--uefi`.

- A converge that reaches `ufw_base` shuts the forwarded ssh out: the port forward arrives from the emulated
  gateway `10.0.2.2`, which no site's admin sources hold. The trial site states it (a foreign row of
  `policy.yml` for `10.0.2.2/32` and one flow to the host's `sshd`, `fundament flows --apply` in the copy)
  before a run that gets that far; a machine that has locked itself out is restored from a snapshot.

- A hub (class `cloud-hub`): its firewall admits ssh on the tunnel interface only, so the forwarded login from
  `10.0.2.2` is shut out at the firewall's first run, and again at the reboot into the Proxmox kernel. A provider's
  console is what a trial machine lacks: before the converge put the rule the firewall role keeps, tagged
  `fundament-wg-fallback`, into `INPUT` of the legacy tables for `10.0.2.2` and port 22, and have a unit of the machine
  set it again at every boot. The node's name is set on the machine too (`hostnamectl set-hostname`), since the
  install refuses a node that is not named as the model names it. The converge's `--at` takes an address no host of
  the site holds: `TRIAL_HOST_ADDRESS` names it.

- UEFI (`up --uefi`, Ubuntu only): OVMF from Debian's archive (package `ovmf`, fetched and unpacked like qemu),
  on a q35 board with SMM. The machine gets its own copy of the firmware code and of a variable store
  (`vm/ovmf_code.fd`, `vm/ovmf_vars.fd`), so what a guest enrols or queues stays in that machine; `snapshot`
  and `restore` carry the variable store with the disks. `--secure-boot on` (default) starts from
  `OVMF_VARS_4M.ms.fd`: Secure Boot enabled with the vendor keys, what Ubuntu's signed shim boots under;
  `--secure-boot setup` from the empty `OVMF_VARS_4M.fd`. `mokutil` works; the enrolment at the console
  (MokManager) needs a person and is not shown. BIOS stays the default; Debian's installer is preseeded for it.

- qemu and bsdtar: Debian's archive (`apt-get download`, apt checks the signed Release files),
  unpacked without root. The system: Debian's netinst installer with a preseed; the ISO is
  accepted only where Debian's CD signing key (the archive's `debian-keyring`) signed its
  SHA512SUMS. Debian's cloud image is not signed, so the installed system is reshaped
  (`reshape.sh`): no ifupdown, no `/etc/network/interfaces`, cloud-init with a NoCloud seed,
  netplan and systemd-networkd, eth0.
- QEMU user networking with `restrict=on`: no route to the guest, the host or the outside. The one
  forward is a proxy this program runs per connection: the names in `ALLOW` of the program, each with
  the role that needs it, on ports 80 and 443, nothing else resolved; the machine's nameserver has no
  route. Decisions: `vm/proxy.log`. A name is added in the program, never to `vm/allow.txt` (rewritten
  at each start), and only where a role names the URL and pins the artifact. One exception, for a
  throwaway state only: a vendor installer's own fetches (which no role pins) are let through for that
  state by `allow-extra.txt` under `TRIAL_HOST_HOME`, one `name  # what asked for it` per line, each only
  after `vm/proxy.log` shows the installer asked; the list is what a site's fence for that host must allow.
  A name goes on a state's list only for a DOWNLOAD an installer makes. A service that registers the
  machine, accepts terms, takes telemetry or sends anything in a site's name is never let through from
  a trial: a run that stops for such a name is reported, not helped along (a trial of the chat server
  once registered a throwaway machine at the vendor's push service under the site copy's names).
- Proxmox's `pveam` ignores the environment's proxy and reads it from `/etc/pve/datacenter.cfg`: a unit
  of the machine (`reshape.sh`) writes `http_proxy` there once Proxmox runs.

`reshape.sh` also places a file in `cloud.cfg.d` that has cloud-init manage `/etc/hosts`, as a provider's image does:
a role that keeps cloud-init off the node's name must outrank it. A machine made before that line lacks it.

The machine has two serial ports, as a board has: `vm/serial.log` is the first (the firmware's and grub's
output), `vm/serial1.log` the second, the BMC console `ttyS1` that the boot role puts the kernel's console on. A
boot that does not come back shows there. A desktop on this machine ends the next boot's network: the seed's
`unreachable` route to the stand-in nameserver is a route NetworkManager's netplan renderer refuses
(`netplan generate` fails), which ubuntu-desktop selects; a provider's data has no such route.

Not shown by it: the provider's image and the rest of its cloud-init data, the public address, the real network,
the volume's device name (`/dev/vdb`), speed. A killed `up` during the install leaves a half
machine: `destroy`, start again. No process is killed by name: the pid is in `vm/qemu.pid`.
