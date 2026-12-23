# The `fundament secret` command

## The `fundament` command

`python/cli` is the distribution `fundament-cli` with the script
`fundament`: a dispatcher over the entry-point group `fundament.commands`.
A command is a callable taking the remaining argv and returning an exit
code; its package owns its parser and its exit codes. `fundament-secrets`
registers `secret`. One name from the start, so `fundament secret` never
migrates from a separate program; the ops CLI unit grows the dispatcher.

```
fundament --help
fundament secret --help
```

## Subcommands

`fundament secret [--site DIR] <op> ...`: the site is the option `--site DIR`, as in
every fundament command ([../converge/index.md#the-commands](../converge/index.md#the-commands)),
before or after the op, relative to the working directory; omitted, the nearest `site.yml`
at or above the working directory. Every call but `slots` goes
through the store ([index.md#store-operations](index.md#store-operations)).
The command is the operator's; an agent never runs it against a store
([index.md#the-agent-boundary](index.md#the-agent-boundary)).

| Op | Does |
|---|---|
| `init-store [--remote URL]` | create the git-crypt store at the controller's checkout path, the default `~/.config/fundament/secrets/<site>.<base domain>` when the settings file names none: `git init`, `git-crypt init`, the attributes, the sentinel, one commit, the repository it belongs to recorded in the settings file before; with `--remote` the remote added and pushed with the branch tracking it ([providers.md#creating-a-store](providers.md#creating-a-store)); refused (exit 2) on a path off the rule, without git-crypt, on a directory that is not empty, and on a site whose store is not git-crypt |
| `init <ref>` | fill a `generate` slot through the slot's generator; prints only the public fields and the public file's path |
| `put <ref> --from-file F [--kind K] [--replace]` | import a value from a file, create-only unless `--replace`; an identical replace reports `unchanged`; `--kind` names the kind of a ref no slot derives; into a slot with a pair generator it writes the public half and prints the file to commit ([index.md#public-halves](index.md#public-halves)); `--replace` on a `pinned` slot is refused before the prompt, exit 2, naming the rotation procedure where the product has one ([index.md#slots-and-gates](index.md#slots-and-gates)) |
| `get <ref> --to-file F [--mode M] [--owner U] [--group G] [--kind K]` | write the value to a new file |
| `get <ref> --print [--kind K]` | write the value to stdout when it is a terminal; refused into a pipe or a file and in an agent session ([Rules](#rules)) |
| `exists <ref>` | exit 0 when present, 3 when absent |
| `list [prefix]` | the refs under a prefix |
| `rm <ref>` | remove the ref and its public file |
| `hold -- COMMAND [ARG ...]` | open the store once, run COMMAND with it held, close it when COMMAND has ended ([One opening for a script](#one-opening-for-a-script)) |
| `status [--remote]` | each provider's state |
| `check` | the path rule (`Store.boundary`), then the findings of `Store.check`; fails when there is one; prints `Store.walk_warnings` to stderr without changing the exit code |
| `slots` | the slots the model derives, one line each: the ref, `kind=`, `gate=`, `generator=` (`-` for none), `required=yes\|no`, `part=<name>` for a slot of a part (those follow the site's own, and the line count is printed after them) and, for a slot whose generator makes a pair, `public=` the public file's path; reads the site only: no store is opened, no provider read, nothing written, so it runs before a store or a `secrets:` key exists |
| `import --map M --from DIR [--apply]` | migrate an old store ([Migration](#migration)) |

`check` refuses (exit 2) when a local store path breaks the path rule
([index.md#boundary-1-the-path-rule](index.md#boundary-1-the-path-rule)),
printing one line per path with the reason, before it looks at any ref: a
store there is readable by every agent on the controller. For git-crypt it
reports the checkout, its git dirs and their contents
([providers.md#the-checkout](providers.md#the-checkout)). A settings file
that breaks the rule or its owner and mode check, a `$HOME` that
disagrees with the passwd home and a uid without a passwd entry fail
every subcommand, `check` included,
when the store is opened, with the "store unavailable" exit code
([index.md#controller-settings](index.md#controller-settings)); so do a store
of another repository, one that records none, and one still under the bare
site name ([index.md#whose-store-it-is](index.md#whose-store-it-is)).

## One opening for a script

A [store closed between runs](providers.md#closed-between-runs) asks at every command that opens
it. A script that makes many such calls is run under one hold:

```
fundament secret hold --site <site dir> -- <script> [argument ...]
```

`hold` opens the store as any command does (one touch or one passphrase, on the terminal), runs
COMMAND, and when COMMAND has ended lets go, so that the store closes unless another run holds
it. The calls of the product that COMMAND makes for this store, in COMMAND itself or in what it
starts, find the store open and ask nothing; a call for another site's store asks as ever.
Everything after the first `--` is COMMAND's, run without a shell, on the same terminal, with the
caller's environment (and `FUNDAMENT_STORE_HELD`, which names the clone). A hold lasts as long as
its command and no longer: no daemon, no timeout.

| How it ends | `hold`'s exit | The store |
|---|---|---|
| COMMAND exits | COMMAND's status | closed |
| a signal ends COMMAND | ends by the same signal | closed |
| Ctrl-C or Ctrl-\\ in the terminal | the terminal sends it to both; `hold` passes none on, and goes on as long as COMMAND does | closed when COMMAND has ended |
| `INT` or `QUIT` sent to `hold` alone | nothing happens: they are the command's to answer | open while COMMAND runs |
| `TERM` or `HUP` sent to `hold` | passed on to COMMAND; `hold` waits for it | closed when COMMAND has ended |
| the terminal is closed | as `HUP` | closed |
| `KILL` to `hold` | none of its own | closed within a moment by the watcher, under COMMAND, which goes on: its next call asks again |
| the watcher killed too, or the machine switched off | | stays open; the next command that opens it says so and closes it at its end, or `git-crypt lock` in the clone |

The last line on the terminal is `secret hold - the command <how it ended>; the git-crypt store is
closed`; `still open` there means another run holds it, or a line above says why it could not be
locked; `left open between runs` means the store is not one that closes.

COMMAND is not run where the store does not open: no terminal to ask on, a refused or wrong
passphrase (exit 4), an agent session (exit 4), a COMMAND that is not there or not executable
(exit 2, nothing asked).

**What a script has to know.** For the whole hold the store is readable to the account, the time
the script waits for a person included. What COMMAND leaves running when it ends holds nothing:
the store closes under it, so a script waits for what it starts. A `TERM` sent to `hold` goes to
COMMAND alone, not to what COMMAND runs. A script that checks that the store is closed does so
after the hold, not inside it.

## Rules

- **No value on argv or in a prompt.** `put` and `import` read files.
- **The plaintext exits are `get --to-file` and `get --print` to a
  terminal.** The stdout ban holds for every other path.
- **`get --print` writes only to a terminal**: with stdout no terminal
  (`isatty`), into a pipe or a file, it is refused with exit 2 and one line
  naming `--to-file`, so a script or a log never holds the value. An agent
  session (`CLAUDECODE=1`) is refused first, before the store opens, as
  `fundament ssh` refuses it; behind that stands the path rule. A
  pseudo-terminal passes `isatty`: the guard stops a capture by mistake,
  not a person who wants the value out. `--print` and `--to-file` exclude
  each other. The value is written exactly as its kind encodes it, no
  newline added; a value that holds its own trailing newline (a `record`)
  keeps it.
- **`fundament person invite` shows a value too**, the one-time code it has
  just stored, under the same two rules: a terminal, no agent session
  ([../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)).
- **The scrollback holds a printed value.** Clear it afterwards (`clear`
  and the terminal's own clear-scrollback); the command does not.
- **`rm` and every `--replace` ask for the ref typed back** on a terminal;
  without a terminal on stdin they refuse. This is a typo guard against
  overwriting or removing the wrong value, never a security control: any
  pseudo-terminal passes it. The prompt shows no value. `put` (create),
  `init` and `import` do not ask, since they overwrite and remove nothing.
  What keeps agents out is the path rule
  ([index.md#the-agent-boundary](index.md#the-agent-boundary)); `get` is
  ungated.
- **`get --to-file` writes only a new file**, opened exclusive and without
  following a symlink, at the given mode (and owner and group, which need
  root). An existing path, a symlink or a device is refused, and so is any
  path below a directory that holds `.git`: plaintext never lands in a
  checkout, the site repository or any other.
- **`--mode` is octal within 0777, without group or other write**:
  setuid, setgid and sticky bits are refused, and so is any write bit for
  group or other, since a writable secret file lets another user swap the
  value; a symbolic mode is refused. Other-read is written with a warning
  on stderr: a consumer file readable by everyone is the operator's call.
  The rule is one library function, `fundament_secrets.secret_mode`
  (`ModeError` on refusal), which `secret_file` applies too
  ([ansible.md#secret_file](ansible.md#secret_file)).
- **One stderr line per call**: `secret <op> <ref> <outcome>`. For
  `get --print` the line comes before the value, so the value ends the
  output and the next prompt follows it.

Exit codes are the table in the `fundament_secrets.cli` docstring: success,
failure, usage or refusal, missing, and store unavailable (locked, denied,
unreachable) are distinct. `status` of an unconfigured provider is a
failure, not "unavailable": the fix is a setting, not an unlock; its
detail names a settings file left at the old place
([index.md#controller-settings](index.md#controller-settings)). `status`
is `denied` for a store path outside the path rule, a checkout mid-rebase,
mid-merge or detached, while a failed expunge's plaintext objects are
still present and while the commit holds a ref that is not encrypted,
naming the repair
([index.md#boundary-1-the-path-rule](index.md#boundary-1-the-path-rule),
[providers.md#interrupted-runs](providers.md#interrupted-runs),
[providers.md#three-checks-keep-plaintext-off-the-remote](providers.md#three-checks-keep-plaintext-off-the-remote),
[providers.md#what-a-read-checks](providers.md#what-a-read-checks));
it changes nothing.

## Migration

`import` moves an old directory-of-files store into the site's store once,
driven by a map the operator writes. It needs the `import` extra (PyYAML),
because old stores are YAML.

```
fundament secret import --map migration.yml --from /srv/old-store
fundament secret import --map migration.yml --from /srv/old-store --apply
```

No prompt, the dry run included, though even the dry run reads every value
of the old store. A ref no slot derives is imported with the row's `kind`;
this is the path for values the model's slots do not cover yet.

The map is a YAML list of rows:

```
- {from: hosts/web1.yml, key: root_password_hash, ref: host/web1/root-password, kind: hash}
- {from: services/idp.yml, ref: service/idp/bind, kind: record}
- {from: ssh/web1_ed25519, ref: host/web1/ssh-host-key, kind: blob}
- {from: ssh/web1_ed25519.pub, public: host/web1/ssh-host-key}
```

- `key` picks one field of a YAML file; without it the whole file is the
  value (a `record` row parses the file as a mapping).
- Every value is kind-checked before anything is written. An unquoted
  number or boolean in an old record fails its row, naming the key: YAML
  typed it, and the record kind takes strings only.
- Create-only: a present ref is skipped. A value imported into a slot
  with a pair generator writes its public half as `put` does. A `public`
  row writes the site's public file; an identical file is skipped, a
  differing one refused.
- Every file under `--from` that no row maps is listed as `unmapped`.
- Without `--apply` it is a dry run that reports what it would write. A
  failed row fails the call after all rows ran.
- A parser's message is never echoed, because PyYAML quotes the offending
  line and that line may hold a value. A broken map is `<map>: not YAML`;
  a broken old-store file is `<map> row <n>: <from>: not YAML`; any other
  unexpected error of a row is reported by its exception type only. The
  import goes on with the next row.
