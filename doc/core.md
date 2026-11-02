# fundament.core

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
