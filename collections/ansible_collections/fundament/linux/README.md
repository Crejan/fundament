# fundament.linux

The host-side content of fundament for Linux hosts: the roles a host's profile runs,
the modules they call, and `site_role`, which runs a site's role on its host. It
depends on `fundament.core` and calls it by fully qualified name
(`fundament.core.controller_files` in `host_kit`, `lookup('fundament.core.secret', ...)`
in `identity_client`). Options of each role: `ansible-doc -t role`.

## What is where

`fundament.core` holds what runs on the controller and what any OS would use
unchanged. A module with an action plugin of its name, which only documents that
action, is controller code; a module that runs on the host belongs with the role
that calls it (`test_core_holds_no_host_side_content`). The dependency runs one way: `converge.yml` takes role names from the
run, so core names no role here. A release is what carries core's `galaxy.yml`, and a
release missing this collection fails per role, by name.

| Role | Documentation |
|---|---|
| `base`, `boot`, `admin_keys`, `local_accounts`, `ldap_client`, `group_limits`, `auditd`, `disk_encryption`, `fail2ban`, `unattended_updates` | `doc/linux.md` |
| `host_kit` | `doc/linux.md#host_kit` |
| `identity_client`, `login_gate`, `ticket_sync`, `ca_trust`, `sshd`, `ssh_host_key`, `ssh_host_cert`, `host_tls`, `user_scratch` | `doc/linux.md` |
| `site_role` | `doc/linux.md#site_role` |
| `apt_source` (include-only) | `doc/linux.md#apt_source` |
| `resolver_file` (include-only) | `doc/linux.md#resolver_file` |
| `release_archive` (include-only) | `doc/linux.md#release_archive` |
| `ssh_server`, `ufw_base`, `monitored_job`, `app_updates`, `udev_rules`, `performance`, `dkms_signing`, `dkms_module` | the role's `README.md` |

| Playbook | What it does |
|---|---|
| `mok_enroll` (variable `host`) | Queues a host's MOK import; a reboot through MokManager follows by hand |

| Module | Called by | Documentation |
|---|---|---|
| `apt_sources`, `hosts_line` | `base`; `apt_sources` also `apt_source` | `doc/linux.md#base`, `#apt_source` |
| `luks_volume` | `fundament.virt.guest_volumes`, `fundament.edge.zulip` | `doc/linux.md#luks_volume` |
| `ca_anchors` | `ca_trust` | `doc/linux.md#ca_trust` |
| `sshd_service` | `sshd`, every role that changes sshd's configuration, `fundament.cloud.cloud_node_image` | `doc/linux.md` |
| `ipa_join`, `krb5_keytab`, `krb5_host_ticket`, `krb5_ccache_guard` (with `module_utils/krb5_host.py`) | `identity_client` | `doc/linux.md#identity_client` |

The host kit's package, `fundament_host`, is Linux too and is delivered only by
`host_kit`.

## The operating systems

Which families this collection supports is the `collection` column of the model's
OS table: `doc/model/catalogue.md#the-products-table`. `rhel` is in it and untested.
FreeBSD is known to the table with nothing shipped: nothing here runs there.
Paths are the product's `doc/`.
