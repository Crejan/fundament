# Converge runner fixes 3

Branch `agent/converge-runner-fixes-3`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-28-converge-runner-fixes-2.md](2026-10-28-converge-runner-fixes-2.md)
and [2026-10-26-host-core.md](2026-10-26-host-core.md).

## Change

Decisions 48 and 49 on what the product's role and the model let through
to Ansible: no second template language on site values, no site host that
is the controller, no delegation, names matched whole, a complete plugin
backstop, no link under the site, and controller files confined to the
role and the release. `fundament-model` 0.6.0, `fundament-secrets` 0.3.4,
`fundament-cli` 0.2.3 (on those two), `fundament.core` 0.6.0;
`fundament-host` stays 0.1.0.

## Decisions

1. **No second template language on site values** (decision 48, ruling
   1). `host_kit` builds the uv URL by Jinja concatenation of a checked
   mirror base and the pins, `(host_kit_uv_mirror or host_kit_uv_upstream)
   ~ '/' ~ version ~ '/uv-' ~ triple ~ '.tar.gz'`; `host_kit_uv_url` is
   deleted. The pins (`host_kit_uv_version`, `host_kit_uv_sha256`,
   `host_kit_python_version`, the new `host_kit_uv_upstream`) are role
   vars, out of the argument specs and `roles.yml`, so the model refuses
   them as params and role vars outrank host vars. New input
   `host_kit_uv_mirror`; `host_kit_python_mirror` becomes a `url`.
   Departure D1: the site option is a base, not a pattern under
   `replace`, which would still be a site-shaped template; a fixed URL
   would leave an isolated site no mirror. Reason: `str.format` on a site
   param read controller memory. Revises
   `2026-10-26-host-core.md#consequences`, which named `host_kit_uv_url`
   as the uv mirror. Home:
   [../host/kit.md#what-a-site-provides](../host/kit.md#what-a-site-provides).
2. **URL and path options** (ruling 1).
   `meta/fundament.yml` gains `url: [option]`; the build writes `{type: url}`, `PARAM_TYPES` gains `url`,
   and `params.url_problem` checks the value at load as an https URL that
   carries no template language and names a remote unicast host: no
   legacy IPv4 form `inet_aton` reads, no loopback, unspecified,
   link-local, multicast or reserved address, IPv4 embedded in IPv6
   included (mapped, compatible, NAT64, 6to4). The raw value is checked
   printable ASCII first, because `urlsplit` drops tabs and line breaks
   silently. Beside it, an Ansible `path` option is a model `path`
   (`rolespecs.SCALARS`), checked by `params.path_problem` as a canonical
   absolute path at load: it reaches argv and file paths, where a leading
   `-` is an option and `..` or `//` another file. `host_kit_prefix`,
   `host_kit_uv_bin` and `host_kit_textfile_dir` are path options; the
   role's guard asserts the three against the same pattern and each
   `host_kit_uv_extra_args` element as a single printable word. Homes:
   [../model/roles.md#url-options](../model/roles.md#url-options),
   [../model/roles.md#path-options](../model/roles.md#path-options),
   [../host/kit.md#order-of-a-converge](../host/kit.md#order-of-a-converge).
3. **The role-surface check is lexical** (ruling 1, decision 49).
   `fundament_model.rolesurface` runs from
   `rolespecs.collect` over every role and collection playbook and blocks
   `roles.yml`, so `make catalogue/roles` and `make check` fail. It is a
   lexical check over the scanned files, not a proof of coverage: a name
   computed at run time and handed to a construct no rule names is beyond
   it, so it refuses the constructs that take computed names, and the
   standing review item (entry 4) is the control. Rules (`RULES` holds
   each reason): `lex`, `format-call`, `format-filter`, `percent`,
   `dunder`, `attr`, `computed-call`, `lookup`, `delegate`, `connection`,
   `hostvars`, `vars`, `target`, `shell`, `include`, `regex-anchor`.
   Scanned: every `.yml`, `.yaml`, `.json` and suffixless file under
   `tasks`, `handlers`, `defaults`, `vars` and `meta`, every task file an
   include names inside the role wherever it lives, and `templates/`
   recursively; the task rules apply to defaults and vars too.
   `str.format` and `%` are template languages beside Jinja; `hostvars`
   only as `hostvars[inventory_hostname]`, because another host's
   variables template in that host's context, and `vars` and a rebound
   magic name reach them too. The `shell` rule also refuses an argv that
   is not a literal list or whose program is templated, and an argv that
   runs a shell (with or without `-c`), `su`, `runuser`, `ssh`, `watch`
   or an interpreter on an inline program, behind any wrapper, `find
   -exec`, `uv run` or `uvx` (the lists are in `rolesurface`);
   `connection` refuses any `ansible_*` assignment; `include` refuses a
   role included by a templated or non-literal name.
   `rolesurface.EXCEPTIONS` is keyed by (owner, path in role, rule, task
   name, task digest, form): the digest covers every key of the whole
   task, the form is the construct's own text, so an entry lifts exactly
   one construct in one unchanged task, any change to that task voids
   it, and the refusal prints the new digest. Reason: keyed by file and
   rule, an exception exempted the whole file, and keyed by form alone a
   task could add `vars:`, `environment:` or `become_exe` around the
   exempted argv. A site role gets none. It holds thirteen: the host
   kit's `umask` wrapper in `env.yml`'s Sync and Install wheels and in
   `main.yml`'s Prune the uv cache (the script a literal, the program and
   its arguments positional parameters, `host_kit_uv_bin` a canonical
   absolute path); `env.yml`'s Prove (a computed argv from the product's
   include vars); `main.yml`'s Probe the installed uv version and Publish
   the build-info metric (templated programs that are canonical absolute
   paths); and `converge.yml`'s `include_role` of `item.role`, once per
   tier play (the runner's rows checked against the release before the
   play). Departure D3: the check lives in the model's
   `rolespecs`, not in `tools/` (stdlib parses neither YAML nor Jinja) or
   a test (product only), so site roles get it too. Departure D6: `shell`
   and `regex-anchor` extend the listed patterns. Home:
   [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
4. **The role-surface rule is a standing review item** of every role
   theme, starting with the base roles: no site value reaches a second
   template language, a shell, a controller delegation or another host's
   variables. Verification of this branch was regression only (decision
   42 regime), no new adversarial pass on the runner.
5. **Loopback names and unroutable segments are not site hosts** (ruling
   2). `inventory.RESERVED_HOSTS`, a superset of ansible-core's
   `C.LOCALHOST` held by a core test; `check_inventory` refuses a host
   named in `FIXED_GROUPS` or `RESERVED_HOSTS` and a projected
   `ansible_host` or jump address `inventory.address_refusal` refuses;
   `segments_of` refuses a prefix overlapping `load_net.NOT_ROUTABLE`.
   Departure D4: segments also refuse unspecified, link-local, multicast
   and reserved ranges. Reason: a site host named `localhost` took over
   `delegate_to: localhost`, reached over ssh at a site address. Homes:
   [../model/inventory.md#the-controller-is-no-site-host](../model/inventory.md#the-controller-is-no-site-host),
   [../model/hosts.md#unroutable-segments](../model/hosts.md#unroutable-segments).
6. **No product role delegates** (ruling 2, departure D2, decision 49).
   ansible-core resets `connection: local` on a delegated task to the
   default transport unless the delegate's name and address are in
   `C.LOCALHOST`, so the ruling's `delegate_to: localhost` with
   `connection: local` does not defend. The check refuses `delegate_to`,
   `local_action` and `delegate_facts`; `run_once` with delegation is a
   `delegate_to`. Home:
   [../converge/index.md#no-delegation](../converge/index.md#no-delegation).
7. **Controller files are confined** (ruling 2, decision 49). `host_kit`'s
   two delegated finds become `fundament.core.controller_files(paths,
   patterns)`, an action in the controller process: regular files only,
   sha256, sorted, a missing directory lists nothing. Its paths lie below
   the calling role's `files/` or the release root, both by real path;
   a relative path, `..`, a path outside both roots, a link on the way, a
   pattern that is a path and a matching entry that is a link are refused.
   The path check is lexical and every read goes by descriptor
   (`fundament_secrets.open_dir`), so the object checked is the object
   read.
   Its paths are the role's own include vars, never a path or glob from a
   host or site variable; a variable may only select among
   product-defined names. Home:
   [../host/kit.md#controller-files](../host/kit.md#controller-files).
8. **Names are matched whole** (ruling 3). `fullmatch` without `^`/`$`
   for every pattern check in model, secrets and `tools/worktree.py`; the
   hash scheme capture stays a prefix. `load_identity._KEY` is a whole
   `authorized_keys` line (the SSH key pattern fix); a command account's
   command refuses control characters. Reason: `$` admits a trailing
   newline. Homes:
   [../model/index.md#whole-name-patterns](../model/index.md#whole-name-patterns),
   [../model/people.md#persons](../model/people.md#persons),
   [../model/people.md#command-accounts](../model/people.md#command-accounts).
9. **The plugin's backstop is complete** (ruling 4, departure D5).
   `site.connection_refusal(key, value, recorded)` refuses every `_` key,
   every `rolespecs.MAGIC` name, every `ansible_*` the projection does not
   write, a recorded key whose value is not exactly its lookup, an
   unrecorded `ansible_become_password`, and a refused `ansible_host`; a
   `RESERVED_HOSTS` name is refused too, all before any host is added.
   Completeness is a test over the pinned ansible-core's variable names.
   Revises `2026-10-28-converge-runner-fixes-2.md#2`, whose check passed
   `_ansible_*` keys and an unrecorded become password. Home:
   [../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin).
10. **No link under the site, ignored or not** (ruling 5, decision 49).
    The boundary walks the site directory on disk without following links
    and refuses a link anywhere under it (`public/` and every dot
    directory included, no exemption) and on the way from the checkout's
    top; HEAD's tree is checked first. The message names the link
    relative to the site directory and says links are not allowed in a
    site. Extends `2026-10-28-converge-runner-fixes-2.md#6`. Reason: the
    store and the gate read and write the worktree's `public/`; an
    exemption would change what a site may hold. Home:
    [../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary).
11. **The gate never walks or writes through a link** (ruling 5). The
    public root must be its own real path; `_write_public` opens the
    half's directory from `/` by descriptor through
    `fundament_secrets.open_dir`, `O_NOFOLLOW` at every component, and
    creates the leaf exclusively;
    `check()` walks the root with `os.walk` and reports a link. Home:
    [../secret-store/index.md#public-halves](../secret-store/index.md#public-halves).
12. **L4 is backlog** (ruling 6): a denial of service only. See Open.

## Consequences

- A site that set `host_kit_uv_url`, `host_kit_uv_version`,
  `host_kit_uv_sha256` or `host_kit_python_version` as a param no longer
  loads: name a mirror base in `host_kit_uv_mirror` (https, layout
  `<version>/uv-<triple>.tar.gz`). A mirror value with a query, user info,
  a non-https scheme or a loopback host no longer loads.
- A host named `localhost` or another name in `RESERVED_HOSTS`, a segment
  on a loopback, unspecified, link-local, multicast or reserved prefix, a
  name or key with a trailing newline, and an authorized key line with
  options or trailing text no longer load.
- Any link under the site directory or on the way to it (committed,
  ignored, in a dot directory, a `.venv` included) refuses the converge,
  named by its path inside the site.
- A role, product or site, that formats, delegates, sets a connection or
  `ansible_connection`, shells (an `action:` shell form and the `pipe`
  lookup included), uses `vars` or a computed lookup, reads another
  host's `hostvars`, assigns a magic name or includes a file outside the
  role fails `make catalogue/roles`, and with it the site's
  `fundament-catalogue-roles` and `make check`.
- A mirror URL on a legacy or embedded IPv4 form no longer loads.
- A site's value for a path option (`host_kit_prefix`, `host_kit_uv_bin`,
  `host_kit_textfile_dir`, any site role's `path` option) must be a
  canonical absolute path, or the site does not load.
- A role whose argv is computed from a variable or names its program by
  one, starts a shell in any form, uses `su`, `runuser`, `ssh` or
  `watch`, runs an interpreter on an inline program (behind any wrapper),
  sets any `ansible_*` variable, or includes a role by a computed name
  fails `make catalogue/roles`.
- A product edit to an exempted task voids its exception; the problem
  prints the task's new digest to re-key it under review.
- `controller_files` refuses a link it used to skip.

## Open

- Limit of the exception digest: it covers the task itself, not what
  encloses it; `vars`, `environment` or `become_exe` on a wrapping block,
  or include vars on the include of an exempted file (`host_kit_uv_bin`
  set there, say), still pass the check. Only product code can write
  them; the standing role-surface review item (entry 4) is the control.
  Home: [../model/roles.md#surface-exceptions](../model/roles.md#surface-exceptions).

- `converge-runner-backlog`: "L4: the snapshot reads every blob into
  memory in one `cat-file --batch` `communicate` (`snapshot.py`,
  `boundary.py`). Stream it and cap the size per blob and in total.
  Denial of service only; the commit is the operator's (decision 48,
  ruling 6)."
- Not verified: no live `ansible-playbook` (the sandbox refuses its local
  RPC port bind), so `controller_files` ran as a function and through the
  action's class attributes, not in a play; its role root comes from the
  task's role path, exercised only through the function and the include
  vars; the reproductions of a delegated task against a site `localhost`
  did not run, since the model refuses the site first; the descriptor
  reads' races were shown by swapping a directory for a link between
  store open and write, not by a concurrent writer.
- Not run: `exec` reading a word starting with `-` as its option under
  bash as `/bin/sh` is taken from the review.
- ansible-core's `config/base.yml` carries `_z_test_entry`, a second
  unprefixed `_` name; the `_` refusal covers it.
