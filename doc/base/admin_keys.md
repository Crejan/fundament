# The admin_keys role

`fundament.core.admin_keys` makes `/etc/ssh/admin_keys/%u` sshd's first
key source and writes root's file there: the automation key the runner
logs in with, then the break-glass keys of root persons. Phase `access`.
Managed hosts are converged as `root`, so this file is the run's own key
source: a wrong file locks the run out, which is why every step below is
ordered.

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the directory, the drop-in path, the
superseded drop-ins, `admin_keys_source` (the key source, spelled once
for the drop-in and the check), the probe login, the key-line pattern
(the model's `load_identity.SSH_KEY`), the sshd unit per family.

## What the binding emits

| Option | From |
|---|---|
| `admin_keys_automation_key` | `Site.automation_public` ([../model/index.md#the-automation-keys-public-half](../model/index.md#the-automation-keys-public-half)); a `Refusal` without it ([index.md#refusals](index.md#refusals)) |
| `admin_keys_root_persons` | `people.root_keys(site)`: enabled persons with `root`, their keys |
| `admin_keys_home_fallback` | false when a share of any of the host's classes mounts `/home` or below (`shares_for_class`), else true |

`admin_keys_home_fallback` adds `.ssh/authorized_keys` as a second source
where logins have local homes; where `/home` is a share it stays off, as a
login whose home is a share cannot read its keys while the share is down.

## Order of a converge

1. **Guard**: the automation key and every root person's key is one whole
   key line. A missing or malformed half stops the role here, before
   sshd reads anything.
2. The key directory and the drop-in directory.
3. **Root's file**, exact, mode 0644: the automation key first, then the
   root persons. Exact, not additive: a removed or disabled person's key
   leaves with the next converge.
4. **The drop-in** `03-admin-keys.conf`, one `AuthorizedKeysFile
   <admin_keys_source>` line, validated with `sshd -t -f` before it
   lands. Its name sorts before the directory client's and the hardening
   drop-ins: sshd takes the first `AuthorizedKeysFile` it reads.
5. **Superseded drop-ins removed**, only after the new one is in place, so
   there is never a moment without a key source.
6. **Effective key source checked**: `sshd -T -C` for root and, with the
   home fallback, for a probe login (`admin_keys_probe_login`, which need
   not exist), so `Match` blocks count. Any value other than
   `admin_keys_source` fails the role, naming the drop-ins that set one:
   the drop-in wins only by sorting first, and a file sorting earlier or
   a `Match` block would take over silently. Not in check mode, which
   wrote nothing to compare.

The handler tests the whole configuration (`sshd -t`) and then reloads
sshd, never restarts it: under `force_handlers` a restart with a broken
configuration would stop sshd for good, and a reload behind an explicit
test cannot. A reload applies the key source to every new connection.
