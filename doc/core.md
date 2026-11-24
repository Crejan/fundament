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
| `site_ca_sign` | action | [below](#site_ca_sign) |
| `site_params` | action | [model/site-roles.md#values-from-the-model](model/site-roles.md#values-from-the-model) |
| `report` | callback | [converge/index.md#the-report](converge/index.md#the-report) |
| `converge` | playbook | [converge/index.md#convergeyml](converge/index.md#convergeyml) |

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

- a path that is relative, holds a `..` component, or lies outside both roots: the
  calling role's `files/` directory and the release root;
- a link at any component of a path, or a matching entry that is a link;
- a pattern that is a path: a pattern is a file-name glob.

A caller passes the role's own include vars (`{{ role_path }}/files/...`), never a host
or site variable.

## site_ca_sign

`fundament.core.site_ca_sign` signs with the site CA in the controller process: `kind: x509`
a CSR with `site/ca/x509` (names as subject alternative names, `usage` `server`/`client`), or
`kind: ssh` a public key with `site/ca/ssh` as a host certificate (names as principals). It
returns `certificate` and `ca`, the CA's public half; the CA key is read from the store into
memory and never leaves the process, and the result is `no_log`.

It signs with `cryptography`, the store's own dependency, not with community.crypto's signing
modules: those take the CA key as a file and run in a target's process, and no product role
delegates ([converge/index.md#no-delegation](converge/index.md#no-delegation)). The host
side uses community.crypto for its key and CSR. The firewall appliance makes its own: the converge's
`trust` area signs the IKEv2 server's request the box made ([network.md](network.md#the-appliance)).

- Idempotent: `current`, the target's certificate, is returned unchanged while it is the CA's,
  for the same key, names (and subject and usage), with more than `renew_days` left.
- `person` (x509 only): the model gives the subject (the login) and the name (the person's mail,
  else `<login>@<base domain>`), and refuses anyone but an enabled person a vpn segment admits
  (`vpn_identity`).
- `kind: intermediate` (a `ca` service): mints or renews the online signer in
  `site/ca/intermediate` (a mint slot), path length 0, signed by the root, its key made once and
  re-signed on renewal (`days`, `renew_days`); writes `public/site/ca/intermediate.pub`;
  `with_key: true` also returns the key, for `step_ca` alone. Refused while the root has path
  length 0 ([identity.md](identity.md#the-online-signer-step_ca)).
- `kind: root`: re-issues a root made with path length 0 with its key, subject and expiry and
  path length 1 (`identity.ca_root`); a root that already allows an intermediate is left alone.
- Refused on a site without `site_ca`: no slot derives the CA's ref. No host scope holds the
  CA refs, so the lookup never renders them; any task may ask for a signature, which is the
  product's and the site roles' own code on the controller.
