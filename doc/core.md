# fundament.core

*Explanation.*

What runs on the controller and any OS would use unchanged: the plugins of the
secret store, the converge playbook and its controller-side plugins. No role lives
here, and a module here only documents the action of its name; host-side content is
[linux.md](linux.md) and the domain collections. The dependency runs one way:
`converge.yml` takes role names from the run, so core names no role of another
collection. Options of each plugin: `ansible-doc`.

| Plugin | Kind | Documentation |
|---|---|---|
| `secret` | lookup | [secret-store/ansible.md](secret-store/ansible.md) |
| `secret_file`, `secret_put`, `secret_init`, `secret_gate` | action | [secret-store/ansible.md](secret-store/ansible.md) |
| `site` | inventory | [converge/index.md#the-inventory-plugin](converge/index.md#the-inventory-plugin) |
| `preflight` | action | [converge/index.md#convergeyml](converge/index.md#convergeyml) |
| `controller_files` | action | [below](#controller_files) |
| `controller_wheels` | action | [below](#controller_wheels) |
| `controller_release` | action | [below](#controller_release) |
| `site_ca_sign` | action | [below](#site_ca_sign) |
| `sha512_crypt` | filter | [below](#sha512_crypt) |
| `iptables_persisted` | filter | whether the rule file the boot restores holds what runs now, per table |
| `site_params` | action | [model/site-roles.md#values-from-the-model](model/site-roles.md#values-from-the-model) |
| `report` | callback | [converge/index.md#the-report](converge/index.md#the-report) |
| `compact` | callback, the converge's console output | [converge/index.md#the-output](converge/index.md#the-output) |
| `converge` | playbook | [converge/index.md#convergeyml](converge/index.md#convergeyml) |

Every plugin that resolves a ref and hands its value to a host is bound by that host's scope,
the lookup's check and refusal (`host_slots`,
[secret-store/ansible.md#lookup-secret](secret-store/ansible.md#lookup-secret)), before the
store is read: `secret` for the task's host, `secret_file` and `site_params` for the host the
bytes land on, the delegate where the task has one. `site_ca_sign` hands out one key, the
online signer's with `with_key`, and only to the ca service's host ([below](#site_ca_sign)).
`secret_put`, `secret_init` and `secret_gate` hand no value to a host.

All collections ship in the CLI wheel, the runner's release: a site never installs
a collection of the product itself
([converge/index.md#roles-from-the-release](converge/index.md#roles-from-the-release)).

## controller_files

`fundament.core.controller_files(paths, patterns)` runs in the controller process: no
inventory host and no transport, so no site host can answer for the controller. It
returns `files: [{path, checksum}]`, sha256, sorted by path; a missing directory lists
nothing; only regular files directly in a path count. Each directory is opened from
`/` one component at a time without following a link, each entry `O_NOFOLLOW` relative
to it and hashed through that descriptor, so the object checked is the object read.

Refused, failing the task:

- a path that is relative, holds a `..` component, or lies outside the roots: the
  calling role's `files/` directory, the release root and the directory
  [controller_wheels](#controller_wheels) writes;
- a link at any component of a path, or a matching entry that is a link;
- a pattern that is a path: a pattern is a file-name glob.

A caller passes the role's own include vars (`{{ role_path }}/files/...`), never a host
or site variable.

## controller_wheels

`fundament.core.controller_wheels(release, beside)` takes a wheel a site pins from a
release, `{path|url, sha256}`, in the controller process: it refuses a digest that is not
the pinned one and a file name that is no `*.whl`, and lays the wheel beside the wheels in
`beside` (read as controller_files reads) in one directory below the run's local
temporary directory. It returns `dir`, which `fundament.linux.host_kit`'s environment task
installs from. An `url` is https and fetched by the controller, not the host.

## controller_release

`fundament.core.controller_release(release)` takes a release archive a site pins,
`{path|url, sha256}`, in the controller process, as controller_wheels takes a wheel: it refuses
a digest that is not the pinned one and a file name that is no `*.tar.gz`, lays it below the
run's local temporary directory and returns its `path`. For a host that must not reach the
release's server: [linux.md#release_archive](linux.md#release_archive).

## sha512_crypt

`value | fundament.core.sha512_crypt(seed)` is the product's one password hash: SHA-512
crypt by passlib, salt the first 16 hex digits of sha256(`seed`), 5000 rounds left implicit,
so the string is `$6$<salt>$<hash>`, the form `openssl passwd -6 -salt <salt>` prints and
every distribution reads (a contract test holds it to a fixed vector). The same value and seed
give the same string on every controller; ansible-core's `password_hash` does not promise that,
since it picks libxcrypt or passlib by what the controller has. passlib is a dependency of the
CLI, so an installed release carries it; a source checkout without it fails the task, naming
it. Like every filter it runs in the controller process: the value never leaves it, the task
that hands the result to a module keeps `no_log`. Its users: `local_accounts` (seed: the
login) and `opnsense_bootstrap` (seed: the API key).

## site_ca_sign

`fundament.core.site_ca_sign` signs with one of the site's CAs in the controller process:
`kind: x509` a CSR with `site/ca/x509` (names as subject alternative names, `usage`
`server`/`client`), a person's VPN certificate with `site/ca/vpn` (`person`, below),
`kind: ssh` a public key with `site/ca/ssh` as a host certificate (names as principals), or
`kind: ssh_user` a public key as a user certificate with the SSH CA in the slot `ca` names, or
`kind: crl` the site CA's list of the revoked host certificates (below). It
returns `certificate` (a CRL, `crl`) and `ca`, the CA's public half; the CA key is read from the store into
memory and never leaves the process, and the result is `no_log`.

An SSH certificate carries no critical option and no extension: the builder adds none, so a
user certificate lacks even the `permit-pty` that `ssh-keygen -s` adds unless `-O clear`.
`key_id` defaults to the first name; `days` is the validity. `ssh_user` refuses `site/ca/ssh`
as `ca` (the key `known_hosts` trusts for a host certifies no person), and any `ca` that is not
a ref under `site/ca/` (refused before the store is read: no other key, a host's key for one,
is a signer), and a key, certified or
signing, other than Ed25519 or P-256. The approvals line calls it with `ca: site/ca/approvals`,
one principal per certificate, `days: 90`, `renew_days: 60`.

It signs with `cryptography`, the store's own dependency, not with community.crypto's signing
modules: those take the CA key as a file and run in a target's process, and no product role
delegates ([converge/index.md#no-delegation](converge/index.md#no-delegation)). The host
side uses community.crypto for its key and CSR. The firewall appliance makes its own: the converge's
`trust` area signs the IKEv2 server's request the box made ([network.md](network.md#the-appliance)).

- Idempotent: `current`, the target's certificate, is returned unchanged while it is the CA's,
  for the same key, names (and subject and usage; for SSH type, key id and no option or
  extension), with more than `renew_days` left.
- `person` (x509 only): a person's VPN certificate under the VPN CA, client usage alone. The
  model gives the subject (the login) and the names, the person's mail and one identity per vpn
  segment that admits them, and refuses anyone but an enabled person such a segment admits
  ([model/people.md#vpn-identities](model/people.md#vpn-identities)). Off a local site
  `member_of` is the person's groups at the directory or at Google, read in the same run, and
  without it nothing is signed. On a site with a `ca` service the controller signs none. `dest`
  writes the certificate on the controller, with the site CA's (`site-ca.pem`) beside it.
- `kind: crl`: the site CA's CRL from `revoked`, the `{serial, at}` rows of the site's
  `public/site/ca/revoked.txt` ([model/secrets.md](model/secrets.md#the-site-ca)), signed with the
  key of `site/ca/x509`: the list the NFS servers' tlshd reads
  ([storage.md#nfs_tls](storage.md#nfs_tls)) and the approval broker reads where its pledge
  release states `reads_tls_crl`; `max_bytes` refuses a list longer than a reader takes (the
  broker's 16384). `current` is the list the host holds; it is kept
  while the same CA signed it, it names the same serials and more than `renew_days` are left
  (`days` is a new list's validity). An empty `revoked` makes a list that names none.
- `kind: intermediate` (a `ca` service): mints or renews the online signer in
  `site/ca/intermediate` (a mint slot), path length 0, signed by the VPN CA, its key made once
  and re-signed on renewal (`days`, `renew_days`); writes `public/site/ca/intermediate.pub`,
  in a play or converge into the checkout, to commit.
  Making the key and signing its certificate are two acts: whether the held certificate is
  current is asked of `public/site/ca/vpn.pub`, and only a signature reads the VPN CA's key.
  `with_key: true` also returns the signer's key, for `step_ca` alone: on any host but the ca
  service's (`ca.signer`; the delegate where the task has one) it is refused before the store is
  read, since the slot is in no host's scope
  ([identity.md](identity.md#the-online-signer-step_ca)).
- Refused when no slot derives the CA's ref: for `intermediate` on a site without a `ca`
  service; for `person` on a site without a vpn segment that takes certificates; for `ssh_user` when the slot `ca` names is not derived. `site/ca/x509` and
  `site/ca/ssh` derive on every site. No host scope holds the
  CA refs, so the lookup never renders them; any task may ask for a signature, which is the
  product's and the site roles' own code on the controller.
