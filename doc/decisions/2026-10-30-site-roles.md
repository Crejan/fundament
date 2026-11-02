# Site roles

Branch `agent/site-roles`. Layout and format:
`../conventions/index.md`. Revises
`2026-10-28-converge-runner-fixes.md#decisions` entry 4 (a site role converges
only once it ships in a release collection; roles of the release still run
only from it) and `2026-10-27-model-revision-4.md#decisions` entry 4 (a site
catalogue carries its own `roles.yml`).

## Change

A site's own roles converge on their host through `fundament.core.site_role`;
the controller child never loads them (decision 69, all eight points as
recommended). `fundament-model` 0.10.0, `fundament-cli` 0.4.0, the core
collection 0.10.0.

## Decisions

1. **Site Jinja runs on the host it configures** (point 1). The child starts
   `ansible-playbook -c local` there, as one step in the role order. Reason:
   builtin lookups alone (`pipe`, `file`) break the boundary in a process that
   holds the store, whatever Jinja's sandbox does, and a version bump must not
   decide a boundary. Refused: a second controller child without the store,
   since it needs the agent socket, which is root on every host of the site,
   and would cut the tier plays at every change of role kind; literal-only
   site roles, since `src` modules and `delegate_to` need no Jinja and a value
   per class would need a substitution language. Cost: `ansible-core` from the
   host's package sources on each host that runs a site role, and on no other.
   Home: [../converge/site_role.md](../converge/site_role.md),
   [../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release).
2. **Per-role copy from the snapshot.** Refused: a second collection root on
   `collections_path`, which the child would resolve and load; a built
   artifact, a second format with no consumer that would also show a host the
   roles of other classes. Home:
   [../converge/site_role.md#order-of-a-converge](../converge/site_role.md#order-of-a-converge).
3. **`ansible.builtin` only** (point 2). The host's package ships no other
   collection, and the named cases need none. Home:
   [../model/site-roles.md#what-a-site-role-is](../model/site-roles.md#what-a-site-role-is).
4. **No secret, for now** (point 3). No lookup value, `bind` or `bound`; no
   named case needs one, and the stage and the params stay free of secrets.
   Not "never": a role that one day needs one gets it through `secret_file`'s
   scope as a file on its host before it runs. A backup role is a product role
   with its own slots. Home: as entry 3.
5. **No dependency, `include_role` or `collections:`** (point 4). Order has one
   home, `after:` rows. Home:
   [../model/site-roles.md#the-tree-check](../model/site-roles.md#the-tree-check).
6. **No `catalogue/roles.yml` in a site; derived at load** (point 5). The run
   reads only the commit, so a generated file would be tracked, the same facts
   twice. The load reads argument specs and `meta/fundament.yml` alone, through
   `rolespecs.read_roles`. Home:
   [../model/site-roles.md#the-load](../model/site-roles.md#the-load).
7. **An allow-list by path, and the whole surface check, no exception table**
   (point 6). Neither protects a boundary under entry 1: one rule set, no site
   fork, and both hold if a defect ever let the child load a site role. Relaxed
   when a site role names a concrete need. Both run in the runner and in the
   program, never at load, since a stray `library/` must not stop the secret
   CLI or the state report: a narrowing of "at load". Home: as entry 5.
8. **`fundament-catalogue-roles --site`** adds the tree check. A flag rather
   than always, since the product tree holds plugins. Home:
   [../model/site-roles.md#check-before-merging](../model/site-roles.md#check-before-merging).
9. **Names on the product's side of the line.** Namespace, short name, option
   prefix, `bound` and `bind` are refused at load. The `bind` refusal covers
   rows of site roles; a site row of a product role stays as it was. Home:
   [../model/site-roles.md#the-load](../model/site-roles.md#the-load).
10. **A site role cannot reboot its host** (point 7). `reboot` refuses a local
    connection; the role writes the distribution's flag, and the reboot belongs
    to the reboot tiers. Home: as entry 3.
11. **A site role is root on its host, jump hosts included** (point 8), stated
    in the site documentation; a site that minds gives its jump hosts no site
    class. Home: as entry 3.
12. **`inject_facts_as_vars = False` in the child.** A site role can replace
    the Python on its host and forge a later task's `ansible_facts`; injected,
    a forged fact outranks an inventory variable. No product role reads an
    injected fact. Home:
    [../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible).
13. **Two run tasks rather than a computed argv**, so the argv stays literal
    for the surface check. Home:
    [../converge/site_role.md#order-of-a-converge](../converge/site_role.md#order-of-a-converge).
14. **`interpreter_python` `auto_silent` in the inner run**, the design note's
    "the system one" replaced: no product file names an interpreter path. Home:
    [../converge/site_role.md#the-inner-configuration](../converge/site_role.md#the-inner-configuration).
15. **A new input, `site_role_log`**, beside the note's four: the log outlives
    the stage. Home: [../converge/site_role.md#the-log](../converge/site_role.md#the-log).
16. **An alias expansion limit**, `yamlio.MAX_NODES`, in `read_yaml` and the
    tree check: an alias bomb in site data would hang a reader before the store
    opens. Home: [../model/index.md#loading](../model/index.md#loading).
17. **The role is `fundament.core.site_role` on today's tree** and moves to
    `fundament.linux` with the OS theme's change set (pending, one name).

## Consequences

- A site moves its roles to `collections/ansible_collections/<ns>/<collection>/roles/`
  and deletes `catalogue/roles.yml`, which is now refused by name.
- Each host that runs a site role gets `ansible-core` from its package sources
  and keeps it.
- A site role uses `ansible.builtin` only, takes no secret and no dependency,
  cannot reboot, and states every mode.
- A site checks before merging:

  ```
  fundament-catalogue-roles --site --out .cache/roles.yml <site>/collections
  ```

- A broken site role anywhere under `collections/` stops every converge, under
  any limit, with exit 2. It stops no secret CLI and no state report.
- The log `site_role_log` on the host grows without rotation.
- The child no longer injects facts as variables: a role reads
  `ansible_facts[...]`.
- `make catalogue/roles` no longer builds fixture site files; the fixtures'
  invented roles live under each site's `collections/`.

## Open

- **Handoff against code: the node limit.** The handoff says a document past
  `MAX_NODES` is refused for every reader. In the code it is `read_yaml` and
  the tree check's own parse of `tasks/`, `handlers/`, `defaults/`, `vars/` and
  `meta/`. `rolesurface.file_hits` parses without it, and an `include_tasks` may
  name a file under `files/` or `templates/`, which the tree check's parse does
  not read: such a document was still in `rolesurface._walk` at a 15 second
  bound, and a harmless file in its place returned at once. The readers of
  `fundament_secrets.cli` and the build hook, on operator input, have no limit
  either. The page states the code:
  [../model/site-roles.md#the-tree-check](../model/site-roles.md#the-tree-check).
- **The reboot flag on dnf.** The metric reads the flag on an apt host only
  ([../host/programs.md](../host/programs.md)); the role declares the EL
  platform, and a site role there has no flag to write.
- **Not verified**: no play ran, inner or outer; no host-side `ansible-core`
  ran (2.12 to 2.19); the RHEL package name; the design note's red-team list
  beyond the tests in `tests/core/test_site_roles.py`. Which of these the
  operator runs:
  [../converge/site_role.md#what-the-operator-still-verifies](../converge/site_role.md#what-the-operator-still-verifies).
