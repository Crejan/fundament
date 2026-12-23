# Set up a controller

*Task.*

The controller is the machine that runs `fundament`: it holds the store's checkout, which is
locked between runs, the run state and the outputs. On the operator's Mac it is a user account of
its own, not the operator's ([the decision](../adr/control-runs-on-the-operators-mac-in-an-account-of-its-own.md)).
A second administrator needs a controller of their own. Nothing here is in the site repository.

## What lives where

Paths under the real passwd home, per site:

| What | Default path | Set by |
|---|---|---|
| The store's settings | `~/.config/fundament/secrets/<site>.<base domain>.toml`: the repository the store belongs to, and what differs from the defaults | `init-store`, or the operator ([../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings)) |
| The git-crypt store checkout | `~/.config/fundament/secrets/<site>.<base domain>`, or the settings' `[git-crypt] checkout` | [../secret-store/providers.md#git-crypt](../secret-store/providers.md#git-crypt) |
| The exported key, where it is kept on this controller | `~/.config/fundament/secrets/<site>.<base domain>.key` | the operator; the product reads it nowhere |
| The store's key, wrapped for the touch | a file of the operator's beside the settings (the `unlock` command names it): ciphertext, useless on another machine | [Close the store between runs](#close-the-store-between-runs) |
| The store's key, wrapped under a passphrase | `key.passphrase.age` at the root of the store's repository, in its remote | [Close the store between runs](#close-the-store-between-runs) |
| The converge's settings | `~/.config/fundament/secrets/converge/<site>.<base domain>.toml` (optional): `state`, `output`, `agent_key_lifetime`, `store_refresh` | [../converge/index.md#controller-settings](../converge/index.md#controller-settings) |
| Run lock, carried `known_hosts`, run directories | `state`, default `~/.local/state/fundament/<site>.<base domain>` | the converge settings |
| Kept run outputs | `output`, default `<state>/out` | the converge settings |
| The ssh agent's socket, a run's or a `fundament ssh` or `fundament cp` session's | `~/.local/state/fundament/secrets/.s/` | fixed |
| `fundament ssh` and `fundament cp` sessions | `<state>/ssh/s-<id>`, removed when the session ends; the record in `<output>/<id>` | the converge settings |
| The site checkout | a clean clone on `main` | [../converge/index.md#what-a-site-provides](../converge/index.md#what-a-site-provides) |

Every store path lies below a directory named `secrets`, which an agent sandbox denies; the
store refuses a path off that rule ([../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule)).
The state and output directories hold no secret.

## The controller account

The Mac is also the operator's own machine, so the controller is a second macOS account on it:
a taken session of the operator's account then reads no store, no key and no CA root among the
controller's files. Everything on this page from here is done in the controller account, and
nothing of the store, the run state or the CA root lies in the operator's. A store that was there
first leaves its clone behind: [end it](#end-a-store-clone-in-the-operators-account).

**The limit.** The controller keeps its tools (`git-crypt`, `age`, `age-plugin-se`, `uv`) under
`/opt/homebrew`, which the operator's account can change. A session of that account that changes
`/opt/homebrew` therefore reaches the store: the next run executes what it put there, with the
store open. The two accounts keep that session from reading the controller's files, not from this
([the decision](../adr/controller-keeps-its-tools-under-homebrews-prefix.md)).

**Preconditions.** The tools the account finds on its own PATH
([below](#the-accounts-own-path)), from Homebrew on a Mac, installed in the operator's account
before the script runs: `brew install git-crypt age uv python@3.14` (3.14 is what the product's `.python-version` names
now; `git` and `make` come with the command line tools). `uv` has to be Homebrew's:
one put under the operator's `~/.local/bin` by uv's own installer is not on the controller's PATH.
The release is installed on the Python that its `python-version` file names, never on the first
`python3` (Apple's 3.9); the install step stops where it is missing and says so
([install-release.md](install-release.md#install-the-published-release)).

**Run it.** A hand step of more than one command is a script with its checks, its cleanup and one
log. In the operator's own account, as an administrator, in a checkout of the product at the
release the site pins, on the Mac (the interpreter is the command line tools' `python3`), with
the values of the site's `site.yml`:

```
python3 tools/probe/controller_account.py --controller <controller> --release <release> \
    --checksum <release_sha256> --source <release_source> [--dry-run]
```

A trial run of a state that is no release builds it instead, from a clone of the product:
`--trial <commit> --product-repo <url or path of the product's repository>` in place of the three
release options. A path is your own checkout, which sits in a home the controller account cannot
enter: the script hands the commit over as a git bundle in its scratch directory (public product,
no secret, removed with the directory) and the controller account clones from that; a URL it
clones as it is.

`--dry-run` checks everything and says what it would change (`would: ...`); where the account does
not exist yet it says how it would be made, names the later steps it cannot check without it, and
ends with `RESULT: PASS (dry run: the account <controller> would be created; ...)`. What to expect:
each step under its own heading, `as expected: ...` lines, `sudo` asking for the operator's password
on the terminal, and as the last line of the log `RESULT: PASS`, or `RESULT: STOPPED at "<step>":
<reason>` with a `next:` line above it. The log is one file,
`~/Library/Logs/fundament/controller-account-<time>-<pid>.log`; it holds no password, key or
passphrase (every line is cut of what looks like a value). The run ends by printing what is left by
hand, with the commands. A run again after a stop is safe: what is done is found done.

Where the account does not exist, a run that is no dry run stops with the System Settings steps
(below) and is run again afterwards. `--create-account` makes it with `sysadminctl -addUser`
instead, a standard user whose password the terminal asks for; the same checks follow.
`--enable-touch-id-sudo` writes the `pam_tid` line (below); without it the line is only shown.

What the script does:

1. As the administrator it checks the account (it creates it only behind `--create-account`): a
   standard user (not an administrator), no Apple ID, a name of the operator's choice
   (`<controller>` below), its home mode 0700 (`chmod 700` through `sudo` where it is not), and
   `sudo -u <controller> -H true` works. By hand: System Settings, Users & Groups, Add User, a
   standard account, no Apple Account.
2. In that account it installs the release the site pins from its published wheels, against the
   checksum the site pins ([install-release.md](install-release.md#install-the-published-release);
   with `--trial`, a clone of the product at the commit and `make install`), checks that `git`, `make`, `uv`,
   `git-crypt`, `age` and the ssh tools are on the path (a missing one is named with its `brew
   install` for the operator's account), makes the settings directory, and copies the hand scripts
   to `~/.local/share/fundament/hand/` there. What it runs there gets the system's `python3` and
   the account's [own PATH](#the-accounts-own-path). A shell in it, from the operator's account,
   is `sudo -u <controller> -H -i`, and its first line is that PATH:
   ```
   export PATH="$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
   command -v fundament
   ```
   `sudo` and the login shell keep the caller's `PATH` (macOS has no `secure_path`), so until that
   line has run, a bare `fundament` is the operator's. `command -v fundament` prints the
   controller's own, `<controller's home>/.local/bin/fundament`; one under the operator's home
   means the line did not take.
3. Do the rest of this page there: the store's clone, the site's clone, the settings, the
   closing of the store.
4. A run is started from the operator's account as the controller account, one command per run:
   ```
   sudo -u <controller> -H env PATH=<controller's home>/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin <controller's home>/.local/bin/fundament converge --site <site dir> --check
   ```
   The `PATH` and the full path, here and for `fundament ssh` and `fundament cp` below
   ([the account's own PATH](#the-accounts-own-path)); the store's closing prints the command with
   its values.
   `-H` is needed: the store anchors at the passwd home and refuses a `$HOME` that names another.
   The passphrase prompt, where one comes, is on the operator's terminal: `age` asks on
   `/dev/tty`, and where the account cannot open that, on its standard input, which the product
   hands on while it is a terminal. So type the run in a Terminal and do not redirect its input.
   `sudo` asks for the
   operator's password; Touch ID instead is `auth sufficient pam_tid.so` in
   `/etc/pam.d/sudo_local` (macOS 14 and later). That is the presence check of the run, and the
   store's own touch or passphrase comes after it.
5. The controller account has a clone of the site repository of its own, on `main`. The operator
   edits and commits in their own clone and pushes to the site's remote; before a run on a
   controller that was idle, `sudo -u <controller> -H /usr/bin/git -C <site dir> pull --ff-only`. The
   operator's account cannot write that clone (the home is 0700), which is the point.
6. A script that opens the store many times is asked once under one hold
   ([../secret-store/cli.md#one-opening-for-a-script](../secret-store/cli.md#one-opening-for-a-script)),
   started as the run of step 4 is, with `secret hold --site <site dir> -- <script>` in place of
   `converge --site <site dir> --check`. The script finds `fundament` on the `PATH` given there.
7. Outputs and run records are read the same way (`sudo -u <controller> -H cat <output>/...`);
   `fundament ssh` and `fundament cp` run as the controller account too, with a terminal.

An agent session on the Mac runs in the operator's account, and its path rule anchors at that
home: it reaches nothing of the controller's.

## The account's own PATH

`sudo` can hand the caller's `PATH` over to the controller account. A program found on it that
the operator's account can change then runs as the controller, with the store open. So whatever
runs there gets a `PATH` of the account's own `~/.local/bin`, the system's directories and, last,
Homebrew's (for `git-crypt`, `age` and `uv`, which macOS has none of), with nothing of the caller's:
the `export` line in a shell, `env PATH=...` in a command from another account, and the hand
scripts set it themselves.

`fundament controller check` says where it found each program, and raises a finding where an
account other than this one and root owns, or can write, the program or a directory on its way,
links followed; the finding names the entry and the account. It reads owners and mode bits, not
access control lists. One case is no finding: what lies under `/opt/homebrew` and only
administrator accounts (the group `admin`) can change is [the limit](#the-controller-account)
above. Its line starts `limit:` instead of `ok:`, a last line `limit: Homebrew's prefix: accepted:`
names the accounts, and the check's exit stays 0 where nothing else is a finding. What another
account can change there, and what lies elsewhere (`/usr/local` included), is a finding.

A command that opens the store, converges or plays refuses the tool that runs where it is not the
account's own: its command, its interpreter or its code is owned by an account other than this one
and root, or lies behind a directory such an account can write, links followed. It stops before
the site or the store is read and names the path and the account. A tool under the account's own
home (a link in `~/.local/bin` to uv's tool directory included) and a root-owned install pass.
`check`, `flows`, `query`, `doc` and `--version` open no store and are not refused, so the shell can
be looked at where it stands ([the decision (proposed)](../adr/a-controller-runs-its-own-tool.md)).

What a converge and `fundament secret` start in the account, and the line that judges it:

| Program | Found by | Line |
|---|---|---|
| `fundament`, its interpreter and its code | the command typed | `tool fundament`; `tool fundament on PATH` where the bare name finds another |
| `git` | `PATH` | `tool git` |
| `git-crypt` | `PATH`; the clone's filters name the path it had at the unlock | `tool git-crypt`, `store filter` |
| the unlock command and its fallback, with the files they are handed | the store's settings | `unlock command`, `unlock fallback` |
| `age`, `age-plugin-se` | `PATH` | `tool age`, `tool age-plugin-se` |
| `ssh`, `ssh-agent`, `ssh-add`, `ssh-keygen`, `rsync` | `PATH` | `tool <name>` |
| an ssh command of git's | the account's git configuration | `git's core.sshCommand` |
| `zensical` (`fundament doc`) | beside `fundament`, else `PATH` | `docs` |
| `ps`, and what a play runs on the controller (`make`, `git`, `bash`, `tar` and others) | `PATH` | `PATH`: its directories |

Not judged: a directory a play's input names and runs from (a build checkout), the site checkout
and, from source, the product checkout, and `/bin/sh`, which is the system's.

A remote is reached the way the account's own git reaches it: its `url.<base>.insteadOf` and
`pushInsteadOf` rewrites and its `core.sshCommand` apply to the store's fetch, push and
`ls-remote` and to the check's read of the site's remote, and `~/.ssh/config` as always
([../secret-store/providers.md#hermetic-git](../secret-store/providers.md#hermetic-git)).

## A first controller

```
fundament secret init-store --remote <url>
fundament secret check
fundament secret init site/automation-key
fundament secret list
```

A store is usable only once it has a remote: every operation needs the branch to track one, so
`init-store` without `--remote` makes the store and `fundament secret status` then prints
`unconfigured` with the message `the branch tracks nothing, not a branch of origin` until the
two commands it printed (`git remote add`, `git push -u`) are run.

`make init` in the site directory (`fundament controller check`) names what is still
missing on the way, each with its command; it creates nothing itself.

Then commit `public/` to the site and import every existing value
([../converge/index.md#the-secret-store-the-operators-half](../converge/index.md#the-secret-store-the-operators-half)).
The exported git-crypt key (`git-crypt export-key`) stays in human custody, outside any synced or
backed-up directory ([../secret-store/providers.md#creating-a-store](../secret-store/providers.md#creating-a-store)).

## A second controller

The controller holds two clones of two remotes, which the operator keeps apart: the store's
clone from the store's remote, and the site checkout from the site repository's remote. Neither is
derived from the other; `fundament controller check` reports each from its own
configuration.

1. Install the release the site pins ([install-release.md](install-release.md));
   `fundament --version` names it. On the path: `ssh`, `ssh-agent`, `ssh-add`, `git`, `git-crypt`.
2. Clone the store's remote with git into the checkout path (a clone, not a worktree), unlock it,
   and set the checkout root to mode 0700. The store's key is opened with the passphrase of
   `key.passphrase.age` ([below](#close-the-store-between-runs)), the one way that needs nothing
   of the first controller; the exported key is the last resort where that file or the passphrase
   is gone:
   ```
   git clone <store remote> ~/.config/fundament/secrets/<site>.<base domain>
   cd ~/.config/fundament/secrets/<site>.<base domain>
   age -d key.passphrase.age | git-crypt unlock -
   chmod 700 ~/.config/fundament/secrets/<site>.<base domain>
   ```
   At `Enter passphrase:` type it [as `age` printed it](#how-the-passphrase-is-typed); nothing
   shows while you type.
   (`git-crypt unlock <exported key file>` in place of the `age` line for the last resort.) A
   clone at another path goes into the store's settings file as `[git-crypt] checkout`. With
   `key.passphrase.age` in the clone and no setting, the store closes between runs on this
   controller from the first run, asking for the passphrase each time, until the touch is set up.
3. Clone the site repository's remote (`git clone <site remote>`, not shallow) and stay on `main`;
   run the commands below in the site directory of that clone. `fundament secret status` then
   refuses with exit 4, `does not record the repository the store belongs to`, and prints one command: it
   appends the repository to the store's settings file. Run it
   ([../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is)).
4. `fundament controller check`, or `make init` in the site directory, which runs it once
   `fundament` is on `PATH`: one line per prerequisite, `ok:`, [`limit:`](#the-accounts-own-path) or
   `finding:` with its fix (the release at the pin, the docs extra, the tools, the converge
   settings, the store and its clone, the automation key, the site checkout, the host keys). Exit 0
   ready, 1 findings, 2 the site does not load. It writes nothing; every fix that creates or imports is a command it names.
5. Import the carried `known_hosts` of the first controller (its `<state>/known_hosts`, by default
   `~/.local/state/fundament/<site>.<base domain>/known_hosts`, which holds no secret), copied over
   as a file:
   ```
   fundament controller import-known-hosts <copy of the first controller's known_hosts>
   ```
   It prints alias and fingerprint of each key it merges; a line that contradicts one carried here
   is refused, naming both fingerprints, and nothing is written. Without the import every managed
   host that still presents its own key rather than its committed half is refused by the probe
   with exit 3, and a host without a half is trusted on first use again.
6. `fundament controller check` again; then `fundament converge --check`.

On a controller that also runs agents: the deny fragment in the site repository's
`.claude/settings.json`, and agents only in worktrees
([../secret-store/index.md#obligation-1-the-deny-fragment](../secret-store/index.md#obligation-1-the-deny-fragment)).

## Close the store between runs

A store with an `unlock` command or `key.passphrase.age` is locked between runs: each command
that opens it unlocks it for the run and locks it at the end, also after a failure or a signal
([../secret-store/providers.md#closed-between-runs](../secret-store/providers.md#closed-between-runs)).
A script run under `fundament secret hold` is one run
([../secret-store/cli.md#one-opening-for-a-script](../secret-store/cli.md#one-opening-for-a-script));
the hand check below judges single commands and is not run under one.
Two independent ways open it: a touch on this Mac, daily, and a passphrase typed, which works on
any machine, so a dead or lost Mac never closes the store. No agent makes, sees or types either.
Both wrappings are made by the operator in a Terminal of their own, in the controller account,
with the store unlocked, and `age` and `age-plugin-se` installed in the operator's account
(`brew install age age-plugin-se`); the script stops at its first step where either is missing.

**Run it.** In the controller account (`sudo -u <controller> -H -i`), the script the account's
set-up copied there; first `--dry-run`, which checks the store and every refusal and says what it
would do:

```
/usr/bin/python3 ~/.local/share/fundament/hand/store_closing.py --key <site>.<base domain> [--site <site dir>] --dry-run
/usr/bin/python3 ~/.local/share/fundament/hand/store_closing.py --key <site>.<base domain> [--site <site dir>]
```

`--key` names the store's default paths (the checkout, the settings file); without it the one
settings file the account has is taken, and `--checkout` and `--settings` name other paths (both
together without `--key`; one of them alone, or neither where the account has more than one settings
file, is a usage error). The end
prints the hand check's and a run's command with this account's values (with `--site`; without it
the site directory is yours to add). Expect: age's passphrase prompt on the terminal (leave it empty), the ten
words printed once, on the terminal and in no log, and a prompt to put them in custody
[as printed](#how-the-passphrase-is-typed) (Enter when done); then the touch dialog once, for the proof that the wrapping opens to the store's key; then
`RESULT: PASS`, and the store is closed between runs from the next command on. With `--site` the
end runs `fundament secret status` as the proof (one more touch). The script refuses where
`key.passphrase.age` or an `unlock` or `unlock_fallback` setting is already there, where the store is
locked, where its tree is not clean or not level with its remote, and where a wrapping's file exists;
nothing is made twice. Where a step fails before its change is committed or written, its files are
taken back; a commit made and not pushed stays, and the stop names the push. The log is
`~/Library/Logs/fundament/store-closing-<time>-<pid>.log` in the controller account's home, read
with `sudo -u <controller> -H cat <log>`. The `age-plugin-se` must be on the `PATH` of the run that
opens the store.

What it does, in this order:

1. **The passphrase copy.** In the store's checkout:
   ```
   echo 'key.passphrase.age !filter !diff' >> .gitattributes
   git-crypt export-key - | age -p -o key.passphrase.age
   git add .gitattributes key.passphrase.age && git commit -m 'store: key under a passphrase' && git push
   ```
   Leave the passphrase prompt empty: age makes ten words itself and prints them once; a passphrase a
   person thinks up is no good here, since the file stays in the remote's history and its guess
   is offline. Put the passphrase where the administrators keep the store's key today (a shared
   password group, and paper in a safe as the last resort), nowhere on this Mac. Everybody with
   access to that custody opens the store, so adding a person to it hands out the store.
2. **The touch.** `brew install age-plugin-se`, then in the controller account:
   ```
   age-plugin-se keygen --access-control=any-biometry -o <identity file>
   git-crypt export-key - | age -r <the age1se1... line printed by keygen> -o <wrapped key file>
   ```
   Both files lie beside the settings file, under the `secrets` segment. The identity file holds
   only a handle: the private key stays in the Secure Enclave and is useless on another machine,
   so this wrapping is never the only one. In the store's settings file:
   ```
   [git-crypt]
   unlock = ["age", "-d", "-i", "<identity file>", "<wrapped key file>"]
   ```
   Absolute paths: the line is an argv, run without a shell. A refused or failed touch exits 1,
   and the product then says so and asks for the passphrase on the terminal (and only where there
   is one: a run from a script fails and opens nothing).
3. **A second administrator** opens the store on their own machine with a clone and the
   passphrase, and then wraps the key for their own Secure Enclave with step 2: nothing of the
   first administrator's is used.
4. **Try the passphrase once**, on a throwaway clone and never on the store itself, with the
   passphrase typed from its custody ([hand check](#hand-check-the-controller-account-and-the-closed-store)).
   The store is not ready before this was done once.

A lost or dead Mac: a new machine with the release, `git-crypt` and `age`; clone the store's
remote; `age -d key.passphrase.age | git-crypt unlock -`, the passphrase typed
[as printed](#how-the-passphrase-is-typed); mode 0700; the rest as in "A second
controller". Then the old Mac's access ends at the remote (its git credential) and, where there is
doubt about what it held, the slots are rotated and the git-crypt key made anew. The old Mac's
Secure Enclave key is lost with it and nobody needs it.

Where `unlock` is not set and the clone holds no `key.passphrase.age` (an emergency clone, a
second controller on Linux), the store is left open as before and `fundament secret status` says
`left open between runs`.

### How the passphrase is typed

`age` prints `age: using autogenerated passphrase "word-word-...-word"`. The passphrase is what
stands between the quotes: ten words of lower-case English, joined by hyphens (`age` 1.3.2,
`cmd/age/age.go`). Write it down in that form and type it in that form: no spaces, no quotes,
nothing left out. Words noted apart are joined by hyphens again, in their order.

## Hand check: the controller account and the closed store

By the operator, on the Mac, once at set-up and after every new wrapping; recorded with property,
date, commit, environment (macOS, `age`, `age-plugin-se`) and result, and handed to the cutover
list. Valid for that commit only.

**Run it.** In the operator's own account, in the product's checkout:

```
python3 tools/probe/controller_check.py --controller <controller> --site <site dir> \
    --checkout <the store's checkout> [--properties 1,2,3,4,5,6] [--tolerance <seconds>]
```

It runs what a script can run and asks for what only a person sees (the touch dialog, a prompt's
words) with a question whose answer goes into the log; Enter alone and `as expected` are answers,
anything else is a difference and is logged with its words, so the text of a dialog is reported by
answering with it. Passphrases are typed at age's own prompt, never into the script, and
[as `age` printed them](#how-the-passphrase-is-typed). Where one is asked, `age` has the operator's
terminal as its standard input, the script keeps only what `age` writes to standard error (no
passphrase, no key), and a step passes only on what `age` said: a wrong passphrase counts as refused
where `age` says `incorrect passphrase`, and a step in which `age` ended before it asked stops with
`age`'s own words. Timings (a
lock within seconds) have a tolerance, 15 s unless `--tolerance` says otherwise. It stops at the
first property that differs, with `RESULT: STOPPED at "property <n>": <reason>` and what to look at;
`--properties` runs a part again. The log is the record: its head holds the date, the macOS, `age`,
`age-plugin-se` and `fundament` versions, the release and the product commit, each property ends in
a `RECORD: <property>: as expected` line, and the last line is `RESULT: PASS`. Hand that file to the
cutover list. The throwaway clone of property 6 is removed by the script's own cleanup (its own
directory, `fb-trial-<pid>` in the controller's home, only).

The properties, and what each asks:

1. `the_controller_account_is_closed_to_the_operators_account`: in the operator's account,
   `ls /Users/<controller>` is refused; `sudo -u <controller> -H true` asks for the presence
   check (password or Touch ID).
2. `the_store_opens_by_touch_and_is_locked_after_the_run`: `fundament secret status --site
   <site dir>` as the controller account (the command of [the controller account](#the-controller-account), step 4): the touch dialog, then `git-crypt: usable <checkout>;
   closed between runs`. Afterwards `sudo -u <controller> -H sh -c "head -c 10
   <checkout>/.fundament-store | od -c"` shows `\0 G I T C R Y P T \0`. Open question: whether the
   Secure Enclave dialog appears for a process started by `sudo -u` from another account. If it
   does not, the touch is not usable in this account and the passphrase is the daily way: say so
   in the record.
3. `a_refused_touch_falls_to_the_passphrase`: cancel the dialog: the line `the unlock command
   failed; the passphrase opens the store instead, or press Ctrl-C`, a passphrase prompt on the
   terminal, and with the right passphrase the status above; with a wrong one `age`'s
   `incorrect passphrase`, a refusal and a store that stays closed. The same from a context without
   a terminal (a `cron` or launchd job): no prompt, the product's `there is no terminal to type the
   passphrase on`, the store closed. The script makes that context inside the controller account,
   so `sudo` keeps its terminal.
4. `the_store_is_locked_after_an_interrupted_run`: start `fundament converge --check`, press
   Ctrl-C, look at the sentinel as above; again with `kill -9` of the `fundament` process (the
   sentinel is ciphertext within seconds); then with `kill -9` of the `fundament` process and of
   the watcher (`pkill -9 -f fundament_secrets.custody`): the store stays open, and the next
   `fundament secret status` says `the store was open and no run held it` and closes it at its end;
   then a reboot in a run, the same. The script does the first three (Ctrl-C is yours, at its
   prompt: the run is in the foreground and you press it). The reboot is two runs of the script:
   `--properties 4r` starts a run, waits until the store is open and tells you to reboot; after the
   login, `--properties 4v` finds the store open with nobody holding it, runs `status`, and expects
   the line above and a closed store.
5. `two_runs_do_not_lock_the_store_under_each_other`: two terminals, a converge in one and
   `fundament secret status` in the other: one touch for both; the one that ends first leaves the
   store open for the other. The script starts the run in the background, runs `status` beside it,
   expects the store still open when `status` has ended, asks how many touch dialogs appeared
   (expected: 1), ends the run and expects a closed store. A run that ends before a `status` is not
   made by it: that direction stays by hand.
6. `the_passphrase_alone_opens_a_new_machine`: in the controller account, `git clone <store
   remote> ~/fb-trial`, `cd ~/fb-trial`, `age -d key.passphrase.age | git-crypt unlock -`,
   `git-crypt status | head`, `cd ~; rm -r ~/fb-trial`. Expect the passphrase prompt, then no line
   naming a file that is not encrypted but `.gitattributes` and `key.passphrase.age`. A wrong
   passphrase: `age` says `incorrect passphrase`, and nothing is opened. The script works on a clone
   of the store's remote only, never opens the store itself, and removes the clone. It asks for the
   wrong passphrase first (any word), then for the right one from its custody; each prompt is
   `Enter passphrase:`. Before them it writes down `sudo -V`, the terminal it runs on, the terminal
   the controller's run is given and whether that run can open `/dev/tty`, none of which asks
   anything. About three minutes.

What was and was not run. The three scripts are tested against stand-ins for the Mac's commands and
the store's tools (the refusals, the order of the steps, the one log, the cleanup, no secret in the
log, the passphrase typed on a real pseudo-terminal); that test is their landing check. Only a Mac shows: whether `sysadminctl` makes the account
soundly and which attribute marks an Apple ID, which `PATH` `sudo` hands a command, whether the
Secure Enclave dialog appears for a process started by `sudo -u`, the touch from another account's
process, `age`'s prompt on the terminal through `sudo`, and the watcher after a sleep. Of that
prompt: a trial that started `age` by one `sudo` and `git-crypt` by a second, joined by a pipe, got
no prompt on a Mac. Why is not known; the pipeline now runs under one `sudo`, and the log of the
next run shows what that run was given. The first
run on a Mac reports each of these in its log.

## End a store clone in the operator's account

A store made before the controller account existed has its first clone in the operator's account,
and the controller one of its own. Until the old one is removed, whoever takes the operator's
session has it, and [the decision](../adr/control-runs-on-the-operators-mac-in-an-account-of-its-own.md)
has the store's checkout and the exported key's custody in the controller account only. It is
removed once the [three conditions](#before-removing) hold, and not before. **Removing cannot be
undone.** An exported key that is meant to be kept goes to its custody first: the controller
account, or off the Mac.

**Run it.** In the operator's own account, as an administrator, in the product's checkout, on the
Mac, with `<site dir>` the site directory of the controller account's clone; first with
`--dry-run`:

```
python3 tools/probe/store_end.py --controller <controller> --site <site dir> [--dry-run]
```

It finds the store's name, the controller's checkout and its remote from `fundament controller
check` there, which opens the store: expect `sudo` asking for the operator's password, then the
touch dialog or the passphrase prompt (`Enter passphrase:`), once per run. It checks the three conditions and stops at
the first that does not hold, with nothing removed. Then it lists each path it will remove; the dry
run ends there, with `RESULT: PASS (dry run: nothing was removed)`. A run asks once (type `remove`),
removes those paths and ends with `RESULT: PASS`. Where nothing of the store lies in the account,
it says so and ends `PASS`. The log is `~/Library/Logs/fundament/store-end-<time>-<pid>.log`; it
names paths and refs, never a key or a passphrase. It refuses an agent session.

### What it removes

In the operator's account, under `~/.config/fundament/secrets/`:

| What | Path | Holds |
|---|---|---|
| The store's clone | `<site>.<base domain>` | while unlocked, the key and every value in the clear |
| The store's settings | `<site>.<base domain>.toml` | paths and commands, no secret |
| An exported key | `<site>.<base domain>.key`, and any other file there that holds the clone's key | the key |
| A wrapping for a touch set up in this account | `<site>.<base domain>.key.se.age` and `<site>.<base domain>.se-identity` | the key, opened by a touch on this Mac |

It stops where the settings name a `checkout`, an `unlock_fallback` or an `unlock` command other
than the one [the closing](#close-the-store-between-runs) writes for the two files above, and where
one of these paths is a symbolic link: it removes by the default paths only, and its `next:` line
says what to move. A git-crypt key there that it cannot tie to the store, and a clone, settings or
key under the bare site name, it names and leaves. The converge's settings
(`converge/<site>.<base domain>.toml`), the run state and the kept outputs belong to the controller
too. They hold no secret, stay, and go by hand once the carried `known_hosts` is imported there
([A second controller](#a-second-controller), step 5).

### Before removing

All three, each seen by the script and not assumed:

1. **The controller's clone is usable and level.** `fundament controller check`, run as the
   controller account, has an `ok: store clone:` line with `fresh`, `unlocked` and `mode 0700`, and
   an `ok: automation key:` line.
2. **The passphrase is proven.** A log of the
   [hand check](#hand-check-the-controller-account-and-the-closed-store) in the operator's account
   records property 6 (`--properties 6`) `as expected` for the controller's checkout, and the run is
   younger than the last change of `key.passphrase.age` there. A store without that file is
   [closed](#close-the-store-between-runs) first.
3. **The old clone holds nothing the remote lacks.** No stash, no changed, untracked or ignored
   file, no second worktree, its git directory inside it, and each of its commits, one that only a
   reflog names included, is in the controller's clone, which condition 1 found at the remote's
   tip. A clone that is only behind passes. The remotes' URLs are not compared (two accounts may
   write one differently); a clone of another store fails on its commits. A commit the store could
   not push is pushed by its next write, which first checks it for plaintext
   ([the transaction](../secret-store/providers.md#the-transaction)); a `git push` by hand skips
   that check.

The script reaches no copy elsewhere: a download, a password manager, a synced folder, a backup or
a snapshot of the disk. Such a copy of the key or of an unlocked clone still gives what it held;
where one may have got out, rotate the slots and make the git-crypt key anew.

Not run on a Mac: the script is tested against the stand-in Mac with real git; the lines it reads
of `fundament controller check` are tested against the real command on a throwaway git-crypt store.

### The ways into the store afterwards

- The controller's clone, opened for each run by the touch where one is set up in that account,
  else by the passphrase.
- Any new clone of the store's remote, with the passphrase (`key.passphrase.age`).
- An exported key, only where one is kept in custody.

**Where no touch is set up, the passphrase is the only way**, for the controller's clone too.
With the passphrase lost and no exported key kept, nobody opens the store again, and every value
in it is lost.

In the operator's account, `make init` in the site directory from then on has `finding: store
clone:` and `finding: automation key:`. Both are expected there: follow neither fix.

## Reach a host

```
fundament ssh <host>
fundament ssh <host> -- systemctl status ssh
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
fundament cp service.key <host>:/etc/<service>/service.key --owner <account>:<account> --mode 0600
fundament cp <host>:/var/log/syslog ./syslog
```

`fundament ssh` and `fundament cp` are the operator's: an agent session is refused
(`CLAUDECODE=1`), and the boundary, a sandbox's write allow on the state, the store's path rule and
the socket path refuse it again
([../converge/index.md#agents-and-fundament-ssh](../converge/index.md#agents-and-fundament-ssh)).
An agent may run `fundament ssh-config`, which prints what a session pins and reads no store.

## Two controllers, one site

**Rule for the operator: two controllers never converge one site at the same time.** The run lock
is per controller, and nothing in the product keeps two controllers apart yet: two runs at once
write the same files, units and firewall rules interleaved, and with two commits a host ends up a
mix of two models. Finish the run on one controller, then start on the other. This holds for
`converge`, `play`, `ca list` and `ca revoke`, `--check` included (the secret gate writes in check mode).

What the product does between runs on two controllers:

- The store: every run brings the store's clone to its remote's tip before the secret gate, or is
  refused with exit 4 ([../converge/index.md#the-store-refresh](../converge/index.md#the-store-refresh)).
- The site checkout: a run converges the commit on `main` here. Pull before every run on a
  controller that was idle; `fundament controller check` says whether `main` is behind its
  upstream.

## Who does what

The operator does all of it, `fundament controller`, `fundament ssh` and `fundament cp` included,
as the controller account on a Mac: `check` opens the store (and closes it again at its end),
`import-known-hosts` writes the run state, `ssh` and `cp` hold the automation key. An agent may write the list of commands and run `fundament ssh-config`; it never
reads the store's paths.

## Concept page

[../secret-store/index.md](../secret-store/index.md); the run:
[../converge/index.md#controller-settings](../converge/index.md#controller-settings).
