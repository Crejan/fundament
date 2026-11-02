# The site_role role

`fundament.linux.site_role` stages one site role on its host and starts
`ansible-playbook -c local` there, with the host's own `ansible-core`. So the
role's Jinja and modules run on the host, never in the controller process that
holds the store
([index.md#roles-from-the-release](index.md#roles-from-the-release)). What a
site role may hold: [../model/site-roles.md](../model/site-roles.md). Decision:
[../decisions/2026-10-30-site-roles.md](../decisions/2026-10-30-site-roles.md).

No profile names this role; the load refuses a row that does
([../model/roles.md#the-role-list](../model/roles.md#the-role-list)).
`converge.yml` includes it for a row whose `run` says so
([index.md#convergeyml](index.md#convergeyml)), and it runs no loop of its own,
since its inputs are bound to the outer loop's `item`.

Inputs: `meta/argument_specs.yml`.

| Input | Set by | Is |
|---|---|---|
| `site_role_name` | `converge.yml`, `item.role` | the fully qualified name; `vars/main.yml` derives the short one |
| `site_role_source` | `converge.yml`, `item.source` | the role's directory in the snapshot, on the controller (`targets.site_role_sources`) |
| `site_role_params` | `converge.yml`, from `fundament_run.site_params` | the host's params file of this role, on the controller |
| `site_role_stage` | role default | where the role is staged on the host; removed after every run, so nothing else lives there |
| `site_role_log` | role default | the inner run's log on the host, kept across runs |

## Order of a converge

1. An `assert` on the shape of `site_role_source`, from that input alone: an
   absolute path ending in a role directory under
   `/collections/ansible_collections/`, no `..`. An empty source would make the
   copy below walk the controller from `/`. The load refuses the row that could
   get there; this holds if a defect ever passed one.
2. `ansible.builtin.package: ansible-core`, without recommends on the Debian
   family. A failure names the package and that on Ubuntu it lies in
   `universe`; nothing else is tried.
3. In check mode with the package missing, the install only reports: a line
   `not evaluated`, and the steps below do not run. It is a `debug` task, in
   the run's log and output, not in `play.json`
   ([index.md#the-report](index.md#the-report)); the install's own `changed`
   is in the recap.
4. Any old stage removed; the stage's parent made 0755, the mode the product's
   other roles keep it at, since `file` would give a parent it creates the
   stage's mode; the stage made, 0700.
5. The role copied from the snapshot, per file (0600, directories 0700), then
   the params, both with `decrypt: false`: site bytes stay bytes on the
   controller and no vault parser reads them. Then `ansible.cfg` and `play.yml`
   from product templates, the short name quoted, since a name like `on` or
   `null` is another YAML scalar. Only that one role is shipped: a whole
   collection would show the host roles of other classes. The stage holds no
   secret, so steps 4 and 5 run in check mode too and report no change.
6. The log touched 0600, since Ansible creates it under the umask. It reports
   no change, also on the run that creates it.
7. The inner run, in the stage, with `ANSIBLE_CONFIG` set: `-i "<host>,"`,
   `-c local`, `-e @params.yml`, and `--check` under the outer check mode. Two
   tasks rather than a computed argv, so the argv stays a literal list for the
   [surface check](../model/roles.md#the-role-surface). A failing inner run
   fails the task, and the host.
8. In `always`: the stage removed.

## The inner configuration

`templates/ansible.cfg.j2`. This is for reproducibility and is no boundary, the
role being root on its host:

- `roles_path` the stage, `collections_path` a directory that never exists,
  `collections_scan_sys_path` off: one role, `ansible.builtin` only;
- `force_handlers` on and retry files off, as outside;
- `log_path` `site_role_log`;
- `interpreter_python` `auto_silent`: the host's own by discovery, since no
  product file names an interpreter path;
- `stdout_callback` `default`: the recap line below comes from it.

`inject_facts_as_vars` stays at Ansible's default here. Nothing outside the
host reads the inner run's facts; the setting that matters is the child's
([index.md#hermetic-ansible](index.md#hermetic-ansible)).

## Params

`targets.write_site_params` writes `<run>/site-params/<host>/<role>.yml`, per
target host and site role, from `params_for` filtered to that role: one
top-level variable per option, since extra vars must be top-level names and
the whole-mapping form of `targets.unsafe_yaml` cannot serve. Every string
carries `!unsafe`, recursively, so a value is never rendered on the host, as on
the controller; ints, bools and nulls stay plain, because `ansible-core` before
2.19 turns an int under the tag into a string, which argument specs refuse.

## Traps

- **`inventory_hostname`** is the model name, hence `-i "<host>,"` rather than
  the implicit `localhost`.
- **`changed`** comes from the `changed=` count on the line after the last
  `PLAY RECAP`, never from a search of the output: a role can print
  `changed=1`. The outer expression reads the inner stdout as untrusted data.
- **`--tags`** selects the role whole, through the outer `apply`; no tags go
  to the inner run.
- **A forged result.** A site role can replace the host's Python, so later
  product tasks on that host return what it chooses.
  [The child's setting](index.md#hermetic-ansible) keeps a forged fact from
  outranking an inventory variable; what `ansible_facts[...]` says about that
  host stays the host's word. A forged warning reaches the console
  ([index.md#the-report](index.md#the-report)). Forged `_ansible_*` keys and a
  huge result were not traced
  ([../decisions/2026-10-30-site-roles.md#open](../decisions/2026-10-30-site-roles.md#open)).
- **`hub_only`.** Such a host runs no site role: the outer `when` holds, and
  `write_site_params` writes for targets only.

## The log

`site_role_log` grows without rotation: nothing in the product rotates or
removes it. Every inner run appends to it, check mode included. Root only. A
site that minds rotates it from a site role of its own.

## What the operator still verifies

No outer play ran, since `ansible-playbook` does not start in the agent
sandbox; the role's tasks went through `load_list_of_blocks` and the evaluation
of their conditions, its templates through `Templar`. Before integration the
operator runs the live test outside the sandbox:

```
uv run pytest tests/core/test_site_roles.py -k live
```

- `test_live_site_role_on_a_local_target_with_the_canary`: a site role on a
  local target, with a canary on the controller. It has passed nowhere yet, and
  it skips the install, so `package`, its rescue and the check-mode branch wait
  for a first real host.
- A distribution's `ansible-core` on a host. The review drove the inner run's
  shape on PyPI's 2.12.0, 2.14.18, 2.16.3 and 2.19.3 on the controller's OS; no
  Debian or Ubuntu package ran, and a host locale that is not UTF-8 was not
  probed.
- The package name on the RHEL family, assumed.
- The assert and the `copy` options, by evaluation and reading only.
