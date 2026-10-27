# Secret store

Branch `agent/secret-store`. Layout and format: `../conventions/index.md`.

## Change

The secret store `fundament-secrets` (`python/secret_store`): refs, kinds,
slots, generators, the git-crypt and keychain providers behind one `Store`;
the `fundament` command (`python/cli`) with `fundament secret`; the
`secrets` binding in `site.yml` and the model's site view; the secret lookup
and actions of `fundament.core`; the keychain and git-crypt probes under
`tools/probe/`. Mechanism: [../secret-store/index.md](../secret-store/index.md).

## Decisions

1. **A `record` is a JSON object of string values with sorted keys**,
   departing from the specification's YAML mapping of quoted strings.
   Reason: JSON types every value explicitly, so the YAML typing trap (an
   unquoted number or boolean) cannot occur in the store; it is standard
   library and byte-stable. YAML would need PyYAML or a partial second
   parser in the product; PyYAML stays confined to the one-off migration.
   Home: [../secret-store/index.md#kinds](../secret-store/index.md#kinds).
2. **`ssh-key` writes ed25519 by default and rsa on request**, `bits` for
   rsa only, with a floor and a default in `SshKey.params`. Reason: a site
   may face an appliance that accepts nothing but RSA; ed25519 everywhere
   else. Home: [../secret-store/index.md#generators](../secret-store/index.md#generators).
3. **All key material is computed in Python**: X25519, the ed25519 public
   key, RSA primes (small-prime sieve, Miller-Rabin), the
   `openssh-key-v1` encoding. Reason: no subprocess and no key temp file on
   the controller, no dependency; the code runs once per key, so constant
   time is not needed and an rsa key's seconds are acceptable. Same home.
4. **One command, `fundament`, a dispatcher over `fundament.commands`**
   (`python/cli`); the store registers `secret`. Reason: one name from the
   start instead of a `fundament-secret` that would later migrate to
   `fundament secret`; the ops CLI grows the dispatcher. Home:
   [../secret-store/cli.md#the-fundament-command](../secret-store/cli.md#the-fundament-command).
5. **An agent writes a secret only through a generator, enforced by the
   terminal.** `put`, `rm`, `import` (the dry run included) and every
   `--replace` need a terminal on stdin and the ref (the site name for `import`) typed back;
   no value on argv, in a prompt or on stdout; `get --to-file` writes only a
   new file outside any directory holding `.git`. Reason: an agent has no
   terminal, so the rule is mechanical. Home:
   [../secret-store/cli.md#rules](../secret-store/cli.md#rules).
6. **The store reaches the model only through the entry point
   `fundament.secrets.site`; the model depends on the store.** The view
   reads `site.yml` alone until the model's revision 3. Reason: the ref
   grammar, slot contract and binding are the store's; the store stays
   importable without the model. Home:
   [../secret-store/index.md#site-view](../secret-store/index.md#site-view).
7. **A ref's provider is a function of the ref; limits refuse.** Routes are
   a mapping of prefix to provider type, longest whole-segment prefix wins;
   a value past a provider's limits is `LimitExceeded`, never sent
   elsewhere. Reason: no search, no ref in two places. Home:
   [../secret-store/index.md#routes-and-limits](../secret-store/index.md#routes-and-limits).
8. **A missing required setting makes a provider `unconfigured`; anything
   unknown fails at once.** Reason: a controller that never uses a provider
   the site routes to can still open the store; a typo in a table, key or
   `FUNDAMENT_SECRETS_*` name never passes silently. Home:
   [../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings).
9. **`delete` removes the ref's public file.** Reason: a stale public half
   is worse than none. Home:
   [../secret-store/index.md#store-operations](../secret-store/index.md#store-operations).
10. **The git-crypt sentinel header is checked before every operation**,
    not only in `status`. Reason: a clone without the key still reports
    the git-crypt attribute, and the probe pushed plaintext from one. With
    the attribute check before the write and the committed-blob check
    before the push, three checks together keep plaintext off the remote.
    Home: [../secret-store/providers.md#the-sentinel](../secret-store/providers.md#the-sentinel).
11. **The sentinel is JSON `{format, site}`.** Reason: a checkout of
    another site's store is refused, not written into. Same home.
12. **A git-crypt write is one transaction; a loser resets to its start and
    pulls.** Pending commits are pushed first (failing that: `NotPushed`,
    nothing changed); after a same-ref conflict the loser drops only its
    own commit and ends clean at the remote's tip; a push failure after the
    commit keeps it for the next write; a pending commit that conflicts
    with the remote is kept, every write fails naming its ref until a
    person resolves it in that checkout, reads keep working; nothing is
    ever forced. Reason: a pending commit may hold a minted value whose
    predecessor is already void, so only a person may drop it; the rest
    is what the probe's cases a-f proved. Home:
    [../secret-store/providers.md#the-transaction](../secret-store/providers.md#the-transaction).
13. **The keychain uses a direct `ctypes` SecItem transport now; the signed
    helper is deferred** until the operator's unsandboxed probe run refuses
    the direct path. The operations sit on a transport protocol the helper
    would implement. Reason: the sandboxed probe cannot tell a missing
    entitlement from the sandbox's own refusal, so it decided nothing.
    Home: [../secret-store/providers.md#the-transport-seam](../secret-store/providers.md#the-transport-seam).
14. **Keychain `max_bytes` is a required setting with no default.**
    Reason: the limit is not measured yet; the provider stays
    `unconfigured` rather than run on a guess. `status` reads an account no ref can
    be, so it touches no item; `replace` adds when the item is absent.
    Home: [../secret-store/providers.md#keychain](../secret-store/providers.md#keychain).
15. **No vars plugin; secrets are bound lazily through the lookup.**
    Reason: a binding templated only where a task uses it reads a secret
    for that task alone; a vars plugin would resolve secrets into every
    host's variables. Home:
    [../secret-store/ansible.md#lookup-secret](../secret-store/ansible.md#lookup-secret).
16. **`secret_file` requires pipelining** and runs its module twice at
    most, the bytes only on the second call. Reason: without pipelining
    Ansible writes module and value to a temporary file, and core's `copy`
    and `template` write a controller temporary file; the checksum call
    keeps an unchanged file from ever receiving the bytes. Home:
    [../secret-store/ansible.md#secret_file](../secret-store/ansible.md#secret_file).
17. **Each plugin's `DOCUMENTATION` is its one options source**; the
    actions' argument spec is derived from it. Reason: one dict, two
    readers. Home: [../secret-store/ansible.md](../secret-store/ansible.md).
18. **The two actions that hold a value (`secret_file`, `secret_put`) force
    the task's `no_log`**, not only their result's, before any module
    call; gate and init results stay visible. Reason: core derives a
    module invocation's `no_log` from the task, so the target would log
    the invocation otherwise. Home:
    [../secret-store/ansible.md#no_log](../secret-store/ansible.md#no_log).
19. **`secret_put` keeps `src` on any failed write and removes it once the
    value is stored**, a value committed in the controller's checkout but
    not pushed counting as stored (`push_pending`, a warning); a failed
    removal fails the task; a ref that appeared meanwhile fails loudly.
    Reason: a minted credential is never lost, and never left on the
    target silently. Home:
    [../secret-store/ansible.md#secret_put](../secret-store/ansible.md#secret_put).
20. **The gate names every missing stop ref first, with no remote check
    and no change; then one remote check per provider before the first
    generate or mint**, optional generate slots included. Reason: a down
    remote must not hide what is missing, and a run that stops leaves the
    store as it was. Home:
    [../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate).
21. **`GeneratorError` joins the error hierarchy.** Reason: an unknown
    generator or parameter had no class. Home: `fundament_secrets.errors`.
22. **`init` fills only a `generate` slot, and only with the slot's own
    generator and parameters**; caller parameters on a slotted ref are
    refused; a ref no slot derives needs the generator named and takes the
    caller's parameters. Reason: a random value in a `stop` or `mint` slot
    would satisfy its gate with a wrong secret, a caller's parameters
    could weaken a slot's value, and an agent could do either without a
    terminal. Home:
    [../secret-store/index.md#store-operations](../secret-store/index.md#store-operations).
23. **A ref that is a prefix of another is refused at write time**, by
    the store for every provider type, asking only the ref's own provider,
    and by the git-crypt provider itself. Reason: a file store cannot hold
    `a` as a file and `a/b` under a directory `a`; the grammar cannot see
    other refs; a ref's provider depends on the ref alone, so a provider
    unconfigured on this controller must not block writes routed
    elsewhere. Home:
    [../secret-store/index.md#refs](../secret-store/index.md#refs).
24. **`put` returns whether anything changed; `NotPushed` carries
    `committed`.** An identical replace is no change (CLI `unchanged`,
    `secret_put` `changed: false`). Reason: git-crypt encrypts
    deterministically, so an identical replace has nothing to commit; a
    caller must know whether a failed push left its value stored. Home:
    [../secret-store/providers.md#the-transaction](../secret-store/providers.md#the-transaction).
25. **git runs with `ssh -o BatchMode=yes` unless the environment or the
    checkout names its own ssh command.** Reason: `GIT_TERMINAL_PROMPT=0`
    does not stop ssh asking on the terminal, and an unattended gate would
    hang. Home:
    [../secret-store/providers.md#unattended-git](../secret-store/providers.md#unattended-git).
26. **`import` never echoes a parser's message**: a YAML error is reported
    by map, row and file, any other row error by its exception type.
    Reason: PyYAML quotes the offending line, which may hold a value.
    Home: [../secret-store/cli.md#migration](../secret-store/cli.md#migration).
27. **`secret_file`'s temporary file is unique and carries the product's
    temp prefix.** Reason: a fixed name left by a killed run would block
    every later delivery; the prefix is what the leftover sweep looks for.
    Home: [../secret-store/ansible.md#secret_file](../secret-store/ansible.md#secret_file).

## Consequences

- A site that uses the store adds `secrets: {type, routes?}` to `site.yml`,
  keeps a store repository (git-crypt) or a shared Passwords group
  (keychain), and gives each controller `~/.config/fundament/<site>.toml`.
- Plays set `fundament_site_dir` and enable pipelining for hosts that
  receive secret files.
- Secrets move from an old store with `fundament secret import --map`, a dry
  run first, then `--apply`, both at a terminal with the site name typed
  back.
- A `secret_put` warning that a push is pending means the controller's
  store checkout holds an unpushed commit; the next write pushes it.
- A write failing with a pending commit that conflicts with the remote is
  resolved by a person in that checkout:
  [../secret-store/providers.md#a-conflicting-pending-commit](../secret-store/providers.md#a-conflicting-pending-commit).
- A keychain site sets `max_bytes` (and `access_group`) after the probe run;
  until then the keychain provider is `unconfigured`.
- `fundament-model` depends on `fundament-secrets`, and its
  `requires-python` follows the store's (`python/model/pyproject.toml`).
  `make lint` covers `collections/`.

## Open

- Not verified: any write to a real keychain, the shared Passwords group,
  sync to a second Mac, a background or launchd session, the keychain size
  limit; the git-crypt transaction against a network remote with two
  controllers, server-side hooks or branch protection; a play against a
  real host (pipelined transfer, become, owner and group, what the target
  logs); `get --owner` and `--group` (need root); an appliance consuming
  an rsa key; an ssh remote under `BatchMode`; a Linux controller; a keychain `list` over real
  items; the profile layer's lazy binding (not built). Procedures:
  `tools/probe/README.md`; listed in
  [../secret-store/index.md#what-the-operator-still-verifies](../secret-store/index.md#what-the-operator-still-verifies).
- Not built: slots, derived refs, entity names and pointers (model revision
  3); a secret rendered by `template` still passes core's controller
  temporary file (a `secret_template` action or acceptance, decided by the
  first unit that renders one); NT hashes are no crypt strings (a scheme
  `nt` or `text`, decided by the people unit).
