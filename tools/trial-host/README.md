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

## A person's rows: the hosted directory's stand-in

A site on a hosted directory (provider type `hosted-ldap`) asks the provider two ways, and a trial has
no provider. `directory_standin.py` and `ldap-standin.sh` answer both from one description of people
and groups, and nothing of a real site is in it: the trial states its own, with group numbers of ten
digits as the provider serves them.

| Asked by | How | Answered by |
|---|---|---|
| the hosts' SSSD and the role's group report | Secure LDAP, `ldaps://<the provider's name>`, the client certificate as the credential | Debian's `slapd` inside the container (`ldap-standin.sh`), on its loopback, the provider's name a line of its `/etc/hosts`, the trial CA a root of that container only |
| the controller's people plays (`network.vpn_groups`, and the signer's own ask in `network.vpn_sign`) | the Admin SDK Directory API over HTTPS: the token endpoint, `users.get`, `groups.get`, `members.hasMember` | `directory_standin.py serve`, on the guest |

    D=$HOME/.cache/gastown/trial-host/directory         # the state of one directory: its CA, its key, its log
    python3 tools/trial-host/directory_standin.py make D DESCRIPTION.json   # CA, certificate, service account key
    python3 tools/trial-host/directory_standin.py ldif D                    # tree.ldif and trial.schema
    python3 tools/trial-host/directory_standin.py serve D --port 18444      # the REST face; requests.log in D
    env "$(python3 tools/trial-host/directory_standin.py env D --port 18444)" ...   # see below

DESCRIPTION.json: `base_domain`, `users` (`login`, `given`, `family`, `mail`, `uid`) and `groups` (a name
to `gid` and `members`, the members as addresses). `make` writes the service account key in the form the
provider's console gives, mode 0600 and never printed; `fundament secret put site/provider/<name>/admin-key
--from-file D/service-account.json` puts it in the trial's store. `ldap-standin.sh DIR BASE_DN NAME`
runs in the container that runs the directory client (`pct push` DIR's files and the script, then
`pct exec`): it installs `slapd` and `ldap-utils` from the container's apt (so `guest-proxy` first),
stops the packaged instance, loads the tree, offers SASL EXTERNAL only and takes the client certificate
the role placed as a trust anchor, so the role's own `ldapsearch -Q` and SSSD work as against the
provider. Run it again after the role placed the certificate (the first converge of the host), and
whenever the description changes.

The product's Google client resolves names itself and takes no proxy, so the REST face is reached
by a `sitecustomize` that `env` writes into D: it resolves the two API names to the stand-in and
**refuses every other name under `google.com` and `googleapis.com`**. Run every command that may ask the
directory (`person enrol`, `person vpn-cert`, `play network.vpn_groups`, `play network.vpn_sign`) under
that environment and never without it: the guest resolves the provider's real names, and a call
without the environment would reach the provider as the site's service account. The CA of D is the one
root those commands trust (`SSL_CERT_FILE` and the Google client's own variables).

What a trial of a hub with a container that runs the directory client needs besides:

- the container's egress proxy (`guest-proxy`) after the container is running, and again after it was
  restarted: a converge that starts at a container without it hangs at its first `apt-get update`, with
  no line in `vm/proxy.log`;
- the three id-map rows of [../../doc/virt.md#an-id-map](../../doc/virt.md#an-id-map) in the container's
  placement (the trial copy, never the site's own file), since the directory's group numbers lie outside
  the default map;
- the hub converge first (it writes the node's delegation and the container's map), then the container's;
- `store --prefix service/approvals/` for the broker's signing key, and `ldap-client <host>` for each
  host with a client slot of its own (the trial copy carries the real store's public halves of both);
- the trial copy's base domain is the trial's (`trial.example.org`), made by replacing the site's in
  `main/` and keeping the trial store's `public/`; the copy's repository is the store's binding, so a new
  tree is a new commit on it.

Not shown by it: the provider's schema beyond what a host asks (the attributes `posixUid`,
`sshPublicKey`, `entryUUID`, `member` and the POSIX classes), that Google answers a lookup by group
number or accepts its own domain-wide delegation, rate limits and the real certificate authority of
the client certificate.

### The record of the trial with the stand-in

Run on 2026-12-23 at product commit f4580d6910df36873859d58551343e7c443579c6, on the machine of
[the trial of unprivileged containers](../../doc/adr/hosted-directory-group-numbers-are-the-providers.md#the-trial-on-a-proxmox-node):
a Proxmox VE node converged by the product, and on it the hub's guests of a site's model, among them
the approval broker. The site is a site's own repository at one commit, its base domain replaced by
the trial's, with a store of the trial's own. The broker is an unprivileged Debian 13 container with the
three rows of the id map in its placement; it runs the directory client and takes procession's release
archive (the release-2026-12-21 one, the digest the model pins). The hosted directory is the stand-in
above: `slapd` inside the container for SSSD and the role's report, a small HTTPS server on the
controller for the people plays. Both serve group numbers of ten digits (3000000001 and up).

Result: the converge of the broker ends at its first run, which stopped on 2026-12-17 at the broker's
page check (`administrators_group`: no such group, SSSD offline), and a second run changes nothing.

1. The node, from the snapshot of the earlier trial: `converge --limit <hub> --no-hubs`, exit 0, 33
   min 36 s, `ok=734 changed=36 failed=0`. It wrote the node's delegation (`root:165536:4294801759` in
   a managed block of `/etc/subgid`, none in `/etc/subuid`) and the container's three `lxc.idmap` lines;
   in the container `/proc/self/gid_map` reads `0 100000 65536` and `165536 165536 4294801759`. A
   second unprivileged container of the model that states no rows (the booking host) is still named by
   `fundament check`; the broker is not.
2. The broker, first run: exit 0, 20 min 14 s, `ok=333 changed=123 failed=0`. The role's report, which
   reads the directory with the client certificate alone (`ldapsearch -Q`) and so needs the server to
   offer SASL EXTERNAL, stayed `not read: ldapsearch failed (rc 16)` until the stand-in offered only that
   mechanism and took the role's certificate as a trust anchor; that is the stand-in's shape, not the
   product's.
3. The broker, second run, after that: exit 0, 9 min, `ok=299 changed=0 failed=0`, and the lines the
   operator's first converge of a host with the client will print:

   ```
   ldap_client group: role-admin (login, sudo grant): known to the host, gid 3000000002; the directory
     gives gidNumber 3000000002, which lies above min_id (10000) and above the uid range, admitted
   ldap_client group: lookup by number 3000000002: answered with one entry
   ```

   In the container, `getent group <the broker's administrators group>` answers its ten-digit number,
   `sssctl domain-status` says Online against the stand-in's name, and `page.service` is active.
4. pledge, built at the release's commit for Linux (`cargo build --release --locked -p p-ledge`, 15 s on
   the guest) runs on the node in its development form (keys in files; `pledge --version`: no release,
   built from unknown) and answers `status` and `keys list` in a state directory of its own. It was not
   set up: that needs a bundle, which `fundament person invite` writes.

Stopped, and not by a defect: `fundament person invite`, `enrol`, `vpn-cert`, `status` and `offboard`
refuse in an agent session (`CLAUDECODE=1`, `python/cli/src/fundament_cli/person.py`), as do the plays
`network.vpn_groups` and `network.vpn_sign` run by name (`OPERATOR_PLAYS`, `converge/play.py`). A person's invitation, pledge's setup from its bundle, the enrolment with the memberships from the
stand-in, the signer's certificate and the broker's converge with the new keys, pledge's connection and
one approval are therefore not shown; the operator decides whether an agent may run them for a person and
a store that are throwaway. What the stand-in's REST face did show is the product's own Google client
(`workspace.directory` and `member_of`, the code the people plays call) answered over TLS: a member, a
non-member, an absent user and an absent group, each as the provider's status; no play ran.

Found about the model, not the product: the plays `network.vpn_groups` and `network.vpn_sign` ask the
provider's REST API with a service account, not Secure LDAP, so a hosted directory has two faces and a
trial needs both. `fundament person enrol` takes no `--at`, so on a trial machine it dials the hub at its
model address, which the trial's ssh shim must be told (`TRIAL_HOST_ADDRESS`); not run.

Where the next run starts, so that nothing above is built again: the machine restored to the snapshot
`broker-done-7945ccf` (the node and the broker converged, the stand-in's LDAP face running in the
broker, which the restore leaves stopped until `pct start 314`; `guest-proxy` after it), the trial copy
with the throwaway person `tprobe` (profile `employee`, no `mac_backup`), the store holding the stand-in's
service account key at `site/provider/<name>/admin-key`, and the stand-in's state under
`$HOME/.cache/gastown/trial-host/directory`. The two commands that come next, once an operator allows an
agent session to run them, are

```
python3 tools/trial-host/trial_host.py fundament person invite tprobe --out OUT        # a terminal
env $(python3 tools/trial-host/directory_standin.py env D --port 18444) TRIAL_HOST_ADDRESS=HUB \
    python3 tools/trial-host/trial_host.py fundament person enrol OUT/tprobe-main.enrolment --out OUT
```

with `directory_standin.py serve D --port 18444` running, `D` the state directory above, `OUT` a
directory of mode 0700 and `HUB` the hub's address in the model (the one its firewall rules name); between
them `pledge serve` and `pledge setup OUT/tprobe-main.pledge --state-dir S --socket-dir R` run on the node
under a terminal, in a home with no `claude` on its `PATH`, with the broker's name a line of the node's
`/etc/hosts`, and the broker is converged again after the enrolment.

Not shown: the provider's own answers (its schema, its delegation, whether it looks a group up by its
number, which stays with the operator's first converge as above), a person's Mac and its keys, the
signer's certificate for a person, pledge's connection to the broker, and anything over the VPN.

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

## The chat server's first converge

`chat-site/trialchat/` is a site of invented names (`example.org`) with one host, `chat`: a `machine` on
Ubuntu 26.04 with the chat server, signed in at an issuer that does not exist, its volume on `/dev/vdb`, the
trial machine's MAC and the emulated gateway `10.0.2.2` as an admin source. It states the push value `false`
and no mail relay. A trial of the chat server makes a copy of it and puts the value or the relay of the point
it shows into the copy (never into this directory):

    T=tools/trial-host/trial_host.py
    python3 $T site --from . --commit HEAD --site-dir tools/trial-host/chat-site/trialchat --name chattrial
    python3 $T store; python3 $T store --prefix host/
    # the three stop slots, each with a one-line file of the trial's own that says it is a placeholder:
    #   service/chat/oidc-client-id, service/chat/oidc-client-secret, site/provider/workspace-sso/service-account
    python3 $T fundament secret put SLOT --from-file FILE
    python3 $T inject-key
    TRIAL_HOST_ADDRESS=192.0.2.10 python3 $T fundament converge --limit chat --no-hubs --rekey chat

`TRIAL_HOST_ADDRESS` and no `--at`: the host is a machine, and `--at` is refused for one. `--rekey chat` is
needed at the first run, since a fresh machine presents another host key than the slot's (without it the run
ends at exit 3 before any task). A relay is a provider row `type: smtp-relay` (host `192.0.2.1`, a login over
starttls) and its slot `site/provider/<name>/password` with a placeholder. Nothing here writes into a
state that holds another site: a second site in a state needs the store remote of the first moved aside (the
remote's path is a constant of the state), and `site/state.json` says which site the next call means.

### The record of the trial of 2026-12-23

At product commit 5b40d8b46c3bd3bc1373187594de869985901a4b (`agent/main`; the form of the push value
85836b66 and d9edcd33, the mail relay 1a37babd, the missing checksum 0fcea37b and 913aed28 are in it). The
installed `fundament` reports "changed files" for it; the checkout's tracked files were unchanged, and why it
says so was not looked into. The earlier trials of the chat server were the decision's of 2026-12-22 and the
restore run (ecb5d13c); the role has changed since only by 1a37babd and 0fcea37b.

The points are in the order they ran, on one machine (Ubuntu 26.04, 16 GiB, 4 cpus) started from the snapshot
`fresh`, which was made before any site ran on it; each point went on from the state the one before left.
`df -h /` before the run: 59 GB free; the lowest during it 53 GB; 59 GB after `restore fresh`.

The proxy's allow list was the program's and the state's (`allow-extra.txt`, seven names of the installer's own
fetches, none added by this trial); `push.zulipchat.com` is in neither. The machine had no route: `getent hosts
push.zulipchat.com` failed and a direct request to an address outside got nothing.

- **The value not set** (host line removed from the copy): exit 2, `ok=0 changed=0 failures=1`, in
   1.4 s, before any task of the host. The line: `host chat:
   fundament.edge.zulip.zulip_enable_push_and_agree_to_terms is required and no level sets it: state true to accept
   the Zulip Terms of Service (https://zulip.com/policies/terms) and register the server for mobile push
   notifications, or false to install without push and accept nothing; the converge changes nothing on this host
   until the site says which (decision 51: the host has a refused input)`. On the machine afterwards: no `zulip`
   user, no `/home/zulip`, no `/etc/zulip`, no `/var/lib/fundament-zulip*`, no package of that name (the proxy's
   lines of that minute are the machine's own boot-time apt and snap traffic).
- **The check run of the fresh host**, value `false`, `converge --limit chat --no-hubs --rekey chat --check`:
   exit 0, `ok=256 changed=80 failures=0 skipped=173`, 8 min 11 s. It stops on nothing: the installer is announced
   ("the real run does with the installer") and skipped, as are the settings, the organisation and the
   registration. What a check run cannot show of a role that needs a state it did not make (the installed
   server) is shown by the first converge below.
- **The first converge**, value `false`, no relay: exit 0, 61 min 19 s, `ok=295 changed=106 failures=0
   skipped=135`. The role's order in the output is the one `doc/edge.md` states: the volume's key and programs,
   the volume found and opened, Postgres bound onto it, the installer fetched against its sha256, unpacked and
   run, the marker, the uploads bound, the dump staging directory, the settings (public name, administrator
   address, push `False`, statistics `False`), the relay (withdrawn: none stated), the IdP block, the
   organisation (made, no bot slot declared), the registration (skipped). The restore point has no task: the
   trial site has no backup entry (the restore run shows it). The installer ran as `install --self-signed-cert
   --email=... --hostname=... --no-push-notifications --no-submit-usage-statistics` (read from the process
   list); its `scripts/lib/install` was read before it ran and registers and accepts the terms only under
   `--push-notifications` and `--agree-to-terms-of-service`. After it: `ZULIP_SERVICE_PUSH_NOTIFICATIONS =
   False`, `ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS = False`, no registration marker, `zulip-django` running, the
   login page answers 302 at the loopback. **The second run**: exit 0, 8 min 42 s, `ok=268 changed=1`; the one
   change is `smartmontools.service` started by the smart exporter, which a virtual machine's
   `ConditionVirtual` refuses at every run (an artifact of making the host a `machine`; nothing of the chat role
   changed).
- **A relay stated** (`192.0.2.1`, port 587, starttls, login `relay@trial.example.org`, a placeholder
   password): exit 0, 9 min 55 s, `ok=269 changed=5` (the settings, the password and the smartd above). Read on the
   machine: `EMAIL_HOST = "192.0.2.1"`, `EMAIL_PORT = 587`, `EMAIL_USE_TLS = True`, `EMAIL_HOST_USER`,
   `NOREPLY_EMAIL_ADDRESS = "noreply@trial.example.org"` and `TOKENIZED_NOREPLY_EMAIL_ADDRESS =
   "noreply-{token}@trial.example.org"` in `/etc/zulip/settings.py`; the password once, as `email_password` in
   `/etc/zulip/zulip-secrets.conf` (`root:zulip`, 0640), and nowhere in `settings.py`; Django on the machine reports
   the SMTP back end with those values. Before it the file held none of them (the relay's lines are withdrawn
   where none is stated). No mail was sent: no test mail was asked, and the address has no route out of the
   machine.
- **The value `true`**, on the machine of point 4 (installed, push `False`): exit 1, `ok=185 changed=3
   failures=1 rescued=1`, 6 min 24 s. The role held `ZULIP_SERVICE_PUSH_NOTIFICATIONS = True`, restarted Zulip, and
   at its last step ran `manage.py register_server --agree-to-terms-of-service`, which printed the vendor's
   terms text and ended after 14.6 s with rc 1 and `Network error connecting to push notifications service
   (https://push.zulipchat.com)`. The role then stopped with its own line (`the registration at the vendor's push
   service was refused; if the name is already registered there, the transfer is the operator's hand step ...
   the marker is not written, the next converge tries again`). The machine's request reached only the trial's
   proxy: one line `DENY CONNECT push.zulipchat.com:443`, and no line that allows it; nothing left the machine. A
   rerun: the same stop at the same task, `ok=184 changed=0 failures=1`, one more `DENY` line; the marker
   `/var/lib/fundament-zulip-push-registration` was never written, the server served throughout (302 at the
   loopback after the restart), and the server's own analytics job logged `ProxyError while trying to connect
   to push notification bouncer` at its hour. The state was then returned to `fresh`.

Names the allow list let through in the run, with their count and cause: `archive.ubuntu.com` (360) and
`security.ubuntu.com` (19), apt; `apt.postgresql.org` (16), the installer's own apt source;
`files.pythonhosted.org` (50) and `pypi.org` (1), the host kit's `uv sync --locked` and the installer's
`uv sync --frozen`; `github.com` (9) with `release-assets.githubusercontent.com` (5) and
`codeload.github.com` (1), the kit's uv release and the installer's source tarball of a dependency, each pinned by
a sha256; `forgeapi.puppet.com` (4), the installer's puppet modules; `download.zulip.com` (2), the installer
tarball; `nodejs.org`, `go.dev` and `dl.google.com` (1 each), the installer's node and Go toolchains, pinned by
the installer's manifests; `api.snapcraft.io` (2), the snap store asked by Ubuntu's packages. Refused: the
`motd.ubuntu.com` (4) and `changelogs.ubuntu.com` (3) news and changelog fetches, `releases.astral.sh` (1), and
the vendor's push name (2, above).

Found about the product: the role's stop after a register call names a refusal and points to the
transfer step where the vendor was not reached at all (the vendor's own line above it says `Network error`),
so a site whose fence blocks the vendor reads a hint that does not fit; and a site that states `true` with no
way out to the vendor runs a Zulip whose settings say push is on and whose registration never was, until the
fence or the value is changed. Neither was changed here.

What the operator's real run is still the first to show: the vendor's answer (a registration that succeeds,
that is refused for a name already held, or that needs the paid plan), the real relay (its handshake, its login,
whether it admits the sender addresses), a `cloud_vm` host (this trial's is a `machine`: no tunnel, no
provider's image, the profile of a rented VM), the restore point against a real repository, the sign-in at the
real issuer, and the public certificate with the vendor's one-time fetch of the verification path.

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
