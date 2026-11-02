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
recommended; the fix round of decision 70). `fundament-model` 0.10.0, `fundament-cli` 0.4.0, the core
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
16. **One bounded reader for a site's YAML**, `yamlio.load_bounded`: 1 MiB of
    bytes before anything is parsed (`MAX_BYTES`; the product's largest
    catalogue file is 14 KB, and a file this size costs some ten seconds and
    400 MB to compose), then 100000 nodes (`MAX_NODES`) and 2 MiB of scalar
    characters (`MAX_CHARS`, a file's own text and as much again), each alias
    use counted; every failure names the file. Reason: `read_yaml` parsed a whole
    file before its limit, in the runner and in the child that holds the store,
    and a surface check's include target had no limit at all. Home:
    [../model/index.md#loading](../model/index.md#loading).
17. **The role is `fundament.core.site_role` on today's tree** and moves to
    `fundament.linux` with the OS theme's change set (pending, one name).
18. **No row names a runner role** (decision 70), `entities.RUNNER_ROLES` the
    name's one home, refused at load; the role's first task asserts the shape of
    its own source. Reason: a site row naming the role, with its inputs as class
    params, got an empty source, and the product's `copy` walked the controller
    from `/`, the one hole the red team found in the boundary's reach. No
    refusal of class values, since a value without a row reaches no host; no
    runner refusal, since `load_site` runs first and the branch could never run.
    Home: [../model/roles.md#the-role-list](../model/roles.md#the-role-list),
    [../converge/site_role.md#order-of-a-converge](../converge/site_role.md#order-of-a-converge).
19. **One wall clock on the tree check**, 30 seconds, refused by name with the
    file it was in; a second layer over entry 16, for what no reader limit
    bounds. Rather than a size ceiling on `templates/` and `files/` or a list of
    slow inputs. Per file each task is digested once and each distinct string
    scanned once. Home:
    [../model/site-roles.md#the-deadline](../model/site-roles.md#the-deadline).
20. **A task include stays inside `tasks/` and `handlers/`** for a site role:
    a file elsewhere escaped the rules of entry 5. Home:
    [../model/site-roles.md#the-tree-check](../model/site-roles.md#the-tree-check).
21. **The stage.** `decrypt: false` on both copies, `collections_scan_sys_path`
    off in the inner run, the stage's parent at 0755, the short name quoted.
    Home: [../converge/site_role.md](../converge/site_role.md).
22. **Product-wide, no product option or exception digest moved.** `with_<name>`
    and `loop_with: <name>` are the lookup `<name>` in the surface check, since a
    loop keyword reached the same plugin past the rule, and ansible-core runs
    `loop_with` from YAML
    ([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface));
    `action: {module: include_tasks}` and `include_tasks: file=...` are followed
    like the plain form; a `map`
    value holds str, int, float, bool, null, list and mapping
    ([../model/catalogue.md#typed-parameters](../model/catalogue.md#typed-parameters));
    `rolespecs.MAGIC` gains `role_names` and `role_uuid`; a malformed `meta/` file is a problem,
    not a foreign exception, by one `except` and no shape checks
    ([../model/site-roles.md#the-load](../model/site-roles.md#the-load)).
23. **Control characters escaped in each line of `report.text`**, the newline
    too, and only `text` writes line ends, so a spec type or a row phase cannot
    forge a line; a multi-line error message is one line. The warnings path is a
    stated limit and no product callback: that path is ansible-core's. Home:
    [../converge/index.md#the-report](../converge/index.md#the-report).
24. **A byte budget per load**, `MAX_LOAD_BYTES` 8 MiB over the YAML under the
    site directory one `load_site` reads, and `MAX_META_BYTES` 64 KiB for each of
    a role's two declaration files (the product's largest is 5.3 KB). Reason: the
    ceilings were per file, and one blob per role added up in the runner and in
    the child that holds the store. Composing costs up to 6 s per MiB, so a load
    stays under a minute however many files a commit adds. Home:
    [../model/index.md#loading](../model/index.md#loading).
25. **`MAX_TEXT` 1 MiB on `templates/` and `files/` text** before the regexes,
    surface rule `size`, the product's own check too. Reason: a 20 MB template
    peaked at 1.9 GB before the deadline; this holds it to some 200 MB of tokens.
    Home: [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
26. **`MAX_DEPTH` 64 in the reader**, naming the file and the keys down to the
    option. Reason: a map nested some hundreds of levels passed the reader and
    crashed `yaml.dump` in `write_site_params` with no name; a site's YAML nests
    a few levels. In the reader, so no second check sits in the writer. Home:
    [../model/index.md#loading](../model/index.md#loading).
27. **A NUL or a newline in an include target or a key is refused**, naming the
    file, so a key cannot forge a report line. Home: as entry 26 and
    [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
28. **The one-reader test by `ast`**, over `python/` and `collections/`, every
    import form and every parser and loader name: the regex over `python/` saw
    one spelling of each call. Home:
    [../model/index.md#loading](../model/index.md#loading).
29. **An `action:` is read as Ansible splits it**, a mapping's `module` too, and
    `include_tasks: _raw_params=...` like `file=...`: `action: {module: "shell
    id"}` passed past the plain form's rule, in product roles as well, and
    `script` and `include_vars` read on the controller. Home:
    [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
30. **A memo on the lookup lexer**, `lru_cache` of 4096 strings by value: a full
    budget of aliased strings took 197 s in the red team's run, and a probe of that
    shape (125 roles, 60 KB strings, 30 aliases) now loads in 7.6 s. The strings
    are a site's model values, no secret. Home:
    [../model/roles.md#lookup-shaped-values](../model/roles.md#lookup-shaped-values).
31. **A ceiling on `public/` files the load reads**, `MAX_BYTES`, refused by name
    before reading, its own and not the load's budget: a key is a line and a CA a
    few KB, `SSH_KEY` has no length, and a 50 MB public half was accepted. Home:
    [../model/index.md#the-automation-keys-public-half](../model/index.md#the-automation-keys-public-half).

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
  any limit, with exit 2. It stops no secret CLI and no state report, except for
  what the load itself reads: a `meta/` file it cannot take or a YAML file past
  the reader's limits is refused at load, naming it. Those are 1 MiB a file,
  64 KiB for a role's declaration files, 2 MiB of text through its aliases, 64
  levels of nesting, 8 MiB of the site's YAML in one load, and no newline or NUL
  in a key.
- A text file over 1 MiB under a role's `templates/` or `files/` is refused,
  naming it.
- A site row may not name `fundament.core.site_role`; a site role's task include
  stays inside `tasks/` and `handlers/`; a tree check over 30 seconds refuses the
  converge, naming the file it was in.
- A `map` option holds no YAML set, binary, date or ordered map.
- A file over 1 MiB at `public/site/automation-key.pub` or the realm CA's path
  is refused, naming it.
- A report line shows a control character from site data as `\xNN`, a newline
  inside a message as `\x0a`, so a multi-line error message is one line of the
  text. A forged module warning still reaches the console unescaped.
- The log `site_role_log` on the host grows without rotation.
- The child no longer injects facts as variables: a role reads
  `ansible_facts[...]`.
- `make catalogue/roles` no longer builds fixture site files; the fixtures'
  invented roles live under each site's `collections/`.

## Open

- **No play ran; the operator's live test comes before integration.** The live
  test skips in the sandbox and has passed nowhere. The builder's handoffs say no
  play ran, inner or outer; the review drove the inner run's shape on PyPI's
  2.12.0, 2.14.18, 2.16.3 and 2.19.3 with its own probe, and no outer play. Not
  run: a distribution's `ansible-core`, the RHEL package name. What the operator
  runs:
  [../converge/site_role.md#what-the-operator-still-verifies](../converge/site_role.md#what-the-operator-still-verifies).
- **The reboot flag on dnf hosts, until the machine theme (decision 66).** Nothing
  reads the flag a site role writes there
  ([../host/programs.md](../host/programs.md)), while the role declares the EL
  platform.
- **Backlog, needs a play:** forged `_ansible_*` result keys, whether
  `_ansible_no_log` can unmask a result among them; a huge module result, whose
  unbounded `stdout` reaches the child's worker; whether `merge_back` pins the key
  of a jump's attacker answering for a first-use target.
- **Stated limits, no code.** A FIFO in the operator's own working tree blocks a
  load there ([../model/index.md#loading](../model/index.md#loading)). U+202E and
  forged host warnings reach the console
  ([../converge/index.md#the-report](../converge/index.md#the-report)). The
  catalogue CLI prints raw, and without `--site` it has no deadline, being for the
  product's own tree
  ([../model/site-roles.md#check-before-merging](../model/site-roles.md#check-before-merging)).
  Six templates at the text ceiling peak near 900 MB
  ([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface)). The
  one-reader test does not see `importlib`, `__import__`, `sys.modules`, `getattr`,
  ansible-core's readers or `tools/`, and nothing uses them for this today
  ([../model/index.md#loading](../model/index.md#loading)).
- **Backlog: a host's public half.** `converge/ssh.py` reads it under `public/`
  after the load, without the ceiling of entry 31.
- **The new values against a real site.** No real site's sizes were measured: the
  first load at its cutover is the check, and a miss is a refusal naming the file.
- **Backlog, the regression review's R4 to R6.** R4: no test holds `action:
  {module: include_tasks}`, so removing that branch would leave `make check` green
  and let that one form past the rules of entry 5, on the host only. R5: one
  parameter of the inner play's test is enough. R6: a flat file over the node
  limit reads "through its aliases" and has none.
- **Handoff against code: binary files and the `size` rule.** The handoff and the
  brief say binary files are skipped. Under `files/` they are; under `templates/`
  the size is read first, so a binary past `MAX_TEXT` gets `size`, and one below it
  `lex: unreadable`. The page states the code:
  [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
- **Handoff against code: a malformed `meta/` file.** The handoff says the
  problem names the file. A file that does not parse or passes a limit is named;
  one in a shape `role_entry` cannot take is reported as the role's `meta/`
  directory (`rolespecs._read`). The page states the code:
  [../model/site-roles.md#the-load](../model/site-roles.md#the-load).
