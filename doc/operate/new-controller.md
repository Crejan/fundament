# Set up a controller

*Task.*

The controller is the operator's machine that runs `fundament`: it holds the store's unlocked
checkout, the run state and the outputs. A second administrator needs a controller of their own.
Nothing here is in the site repository.

## What lives where

Paths under the real passwd home, per site:

| What | Default path | Set by |
|---|---|---|
| The store's settings | `~/.config/fundament/secrets/<site>.toml` (optional) | [../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings) |
| The git-crypt store checkout | `~/.config/fundament/secrets/<site>`, or the settings' `[git-crypt] checkout` | [../secret-store/providers.md#git-crypt](../secret-store/providers.md#git-crypt) |
| The converge's settings | `~/.config/fundament/secrets/converge/<site>.toml` (optional): `state`, `output`, `agent_key_lifetime` | [../converge/index.md#controller-settings](../converge/index.md#controller-settings) |
| Run lock, carried `known_hosts`, run directories | `state`, default `~/.local/state/fundament/<site>` | the converge settings |
| Kept run outputs | `output`, default `<state>/out` | the converge settings |
| The ssh agent's socket | `~/.local/state/fundament/secrets/.s/` | fixed |
| The site checkout | a clean clone on `main` | [../converge/index.md#what-a-site-provides](../converge/index.md#what-a-site-provides) |

Every store path lies below a directory named `secrets`, which an agent sandbox denies; the
store refuses a path off that rule ([../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule)).
The state and output directories hold no secret.

## A first controller

```
fundament secret SITE init-store --remote <url>
fundament secret SITE check
fundament secret SITE init site/automation-key
fundament secret SITE list
```

Then commit `public/` to the site and import every existing value
([../converge/index.md#the-secret-store-the-operators-half](../converge/index.md#the-secret-store-the-operators-half)).
The exported git-crypt key (`git-crypt export-key`) stays in human custody, outside any synced or
backed-up directory ([../secret-store/providers.md#creating-a-store](../secret-store/providers.md#creating-a-store)).

## A second controller

1. Install the release the site pins ([../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli));
   `fundament --version` names it. On the path: `ssh`, `ssh-agent`, `ssh-add`, `git`, `git-crypt`.
2. Clone the store's remote with git into the checkout path (a clone, not a worktree), unlock it
   with the exported key, and set the checkout root to mode 0700. A checkout at another path
   goes into the store's settings file as `[git-crypt] checkout`.
3. `fundament secret SITE status` answers `usable`; `fundament secret SITE check` passes.
4. Clone the site repository on `main`.
5. Copy the carried `<state>/known_hosts` from the first controller (it holds no secret). Without
   it, every managed host that still presents its own key rather than its committed half is
   refused by the probe with exit 3: the first controller accepted those keys on first use.
6. `fundament converge SITE --check`.

On a controller that also runs agents: the deny fragment in the site repository's
`.claude/settings.json`, and agents only in worktrees
([../secret-store/index.md#obligation-1-the-deny-fragment](../secret-store/index.md#obligation-1-the-deny-fragment)).

Not in the product: a command that sets up a second controller or moves the carried
`known_hosts`; two controllers converging one site at once are kept apart by nothing (the run
lock is per controller).

## Who does what

The operator does all of it. An agent may write the list of commands; it never reads the store's
paths.

## Concept page

[../secret-store/index.md](../secret-store/index.md); the run:
[../converge/index.md#controller-settings](../converge/index.md#controller-settings).
