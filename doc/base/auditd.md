# The auditd role

`fundament.linux.auditd` installs the audit daemon with the product's rule
set on hosts that own their kernel's audit subsystem (predicate
`kernel_audit`, by kind: never a container or an appliance,
[../model/roles.md#predicates](../model/roles.md#predicates)). Phase
`harden`. No binding.

Inputs (`meta/argument_specs.yml`): `auditd_immutable`, default false, a
class value: with it the rule set ends with `-e 2` and the kernel refuses
any rule change until the next boot. Mutable by default, so a converge can
correct the rules. `auditd_max_log_file` and `auditd_num_logs` size the
log. Constants (`vars/main.yml`): the package per family, the rules file,
the backlog buffer, the watches (`auditd_watches`: path, permissions,
key).

## Order of a converge

1. **Guard**: the log size and count positive.
2. The package; `auditd.conf` with the log size, the count and rotation.
3. Each watched path is looked up; only existing paths are rendered,
   since a watch on a missing path can fail the whole rule load.
4. The rule set: flush, buffer, the watches, `-e 2` only with
   `auditd_immutable`.
5. Enabled and started.

The handler restarts through `service auditd restart`: the unit refuses a
manual stop, so `systemctl restart` fails. With `-e 2` loaded, new rules
wait for the next boot.
