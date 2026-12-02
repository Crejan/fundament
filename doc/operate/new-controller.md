# Set up a controller

*Task.*

The controller is the operator's machine that runs `fundament`: it holds the store's unlocked
checkout, the run state and the outputs. A second administrator needs a controller of their own.
Nothing here is in the site repository.

## What lives where

Paths under the real passwd home, per site:

| What | Default path | Set by |
|---|---|---|
| The store's settings | `~/.config/fundament/secrets/<site>.<base domain>.toml`: the repository the store belongs to, and what differs from the defaults | `init-store`, or the operator ([../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings)) |
| The git-crypt store checkout | `~/.config/fundament/secrets/<site>.<base domain>`, or the settings' `[git-crypt] checkout` | [../secret-store/providers.md#git-crypt](../secret-store/providers.md#git-crypt) |
| The exported key, where it is kept on this controller | `~/.config/fundament/secrets/<site>.<base domain>.key` | the operator; the product reads it nowhere |
| The converge's settings | `~/.config/fundament/secrets/converge/<site>.<base domain>.toml` (optional): `state`, `output`, `agent_key_lifetime`, `store_refresh` | [../converge/index.md#controller-settings](../converge/index.md#controller-settings) |
| Run lock, carried `known_hosts`, run directories | `state`, default `~/.local/state/fundament/<site>.<base domain>` | the converge settings |
| Kept run outputs | `output`, default `<state>/out` | the converge settings |
| The ssh agent's socket, a run's or a `fundament ssh` or `fundament cp` session's | `~/.local/state/fundament/secrets/.s/` | fixed |
| `fundament ssh` and `fundament cp` sessions | `<state>/ssh/s-<id>`, removed when the session ends; the record in `<output>/<id>` | the converge settings |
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

A store is usable only once it has a remote: every operation needs the branch to track one, so
`init-store` without `--remote` makes the store and `fundament secret SITE status` then prints
`unconfigured` with the message `the branch tracks nothing, not a branch of origin` until the
two commands it printed (`git remote add`, `git push -u`) are run.

`make init` in the site directory (`fundament controller SITE check`) names what is still
missing on the way, each with its command; it creates nothing itself.

Then commit `public/` to the site and import every existing value
([../converge/index.md#the-secret-store-the-operators-half](../converge/index.md#the-secret-store-the-operators-half)).
The exported git-crypt key (`git-crypt export-key`) stays in human custody, outside any synced or
backed-up directory ([../secret-store/providers.md#creating-a-store](../secret-store/providers.md#creating-a-store)).

## A second controller

The controller holds two clones of two remotes, which the operator keeps apart: the store's
clone from the store's remote, and the site checkout from the site repository's remote. Neither is
derived from the other; `fundament controller SITE check` reports each from its own
configuration.

1. Install the release the site pins ([install-release.md](install-release.md));
   `fundament --version` names it. On the path: `ssh`, `ssh-agent`, `ssh-add`, `git`, `git-crypt`.
2. Clone the store's remote with git into the checkout path (a clone, not a worktree), unlock it
   with the exported key, and set the checkout root to mode 0700:
   ```
   git clone <store remote> ~/.config/fundament/secrets/<site>.<base domain>
   cd ~/.config/fundament/secrets/<site>.<base domain> && git-crypt unlock <exported key file>
   chmod 700 ~/.config/fundament/secrets/<site>.<base domain>
   ```
   A clone at another path goes into the store's settings file as `[git-crypt] checkout`.
3. Clone the site repository's remote (`git clone <site remote>`, not shallow) and stay on `main`;
   `SITE` below is the site directory in that clone. `fundament secret SITE status` then refuses
   with exit 4, `does not record the repository the store belongs to`, and prints one command: it
   appends the repository to the store's settings file. Run it
   ([../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is)).
4. `fundament controller SITE check`, or `make init` in the site directory, which runs it once
   `fundament` is on `PATH`: one line per prerequisite, `ok:` or `finding:` with its fix (the
   release at the pin, the docs extra, the tools, the converge settings, the store and its clone,
   the automation key, the site checkout, the host keys). Exit 0 ready, 1 findings, 2 the site
   does not load. It writes nothing; every fix that creates or imports is a command it names.
5. Import the carried `known_hosts` of the first controller (its `<state>/known_hosts`, by default
   `~/.local/state/fundament/<site>.<base domain>/known_hosts`, which holds no secret), copied over
   as a file:
   ```
   fundament controller SITE import-known-hosts <copy of the first controller's known_hosts>
   ```
   It prints alias and fingerprint of each key it merges; a line that contradicts one carried here
   is refused, naming both fingerprints, and nothing is written. Without the import every managed
   host that still presents its own key rather than its committed half is refused by the probe
   with exit 3, and a host without a half is trusted on first use again.
6. `fundament controller SITE check` again; then `fundament converge SITE --check`.

On a controller that also runs agents: the deny fragment in the site repository's
`.claude/settings.json`, and agents only in worktrees
([../secret-store/index.md#obligation-1-the-deny-fragment](../secret-store/index.md#obligation-1-the-deny-fragment)).

## Reach a host

```
fundament ssh SITE <host>
fundament ssh SITE <host> -- systemctl status ssh
```

A shell, or one command, on a model host as root with the site's automation key, in a session
agent that dies with the session ([../converge/index.md#fundament-ssh](../converge/index.md#fundament-ssh)).
Nothing goes into `~/.ssh/config` or the operator's `known_hosts`: the session pins the host keys
this controller pins for a converge, and never trusts on first use. A host the converge would trust
on first use is refused until it was converged once from here or step 5 above imported the carried
file. A pct guest lands in `pct enter <vmid>` on its node. Every session leaves a record in
`<output>/<id>/report.json`, the one place that tells a session from a converge on a host.

A file goes the same way, with owner and mode set on the host
([../converge/index.md#fundament-cp](../converge/index.md#fundament-cp)):

```
fundament cp SITE service.key <host>:/etc/<service>/service.key --owner <account>:<account> --mode 0600
fundament cp SITE <host>:/var/log/syslog ./syslog
```

`fundament ssh` and `fundament cp` are the operator's: an agent session is refused
(`CLAUDECODE=1`), and the boundary, a sandbox's write allow on the state, the store's path rule and
the socket path refuse it again
([../converge/index.md#agents-and-fundament-ssh](../converge/index.md#agents-and-fundament-ssh)).
An agent may run `fundament ssh-config SITE`, which prints what a session pins and reads no store.

## Two controllers, one site

**Rule for the operator: two controllers never converge one site at the same time.** The run lock
is per controller, and nothing in the product keeps two controllers apart yet: two runs at once
write the same files, units and firewall rules interleaved, and with two commits a host ends up a
mix of two models. Finish the run on one controller, then start on the other. This holds for
`converge`, `play` and `ca revoke`, `--check` included (the secret gate writes in check mode).

What the product does between runs on two controllers:

- The store: every run brings the store's clone to its remote's tip before the secret gate, or is
  refused with exit 4 ([../converge/index.md#the-store-refresh](../converge/index.md#the-store-refresh)).
- The site checkout: a run converges the commit on `main` here. Pull before every run on a
  controller that was idle; `fundament controller SITE check` says whether `main` is behind its
  upstream.

## Who does what

The operator does all of it, `fundament controller`, `fundament ssh` and `fundament cp` included:
`check` opens the store, `import-known-hosts` writes the run state, `ssh` and `cp` hold the
automation key. An agent may write the list of commands and run `fundament ssh-config`; it never
reads the store's paths.

## Concept page

[../secret-store/index.md](../secret-store/index.md); the run:
[../converge/index.md#controller-settings](../converge/index.md#controller-settings).
