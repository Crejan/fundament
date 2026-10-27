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

`fundament secret [--site DIR] <op> ...`; the site directory is `--site`,
else `FUNDAMENT_SITE_DIR`, else the working directory. Every call goes
through the store ([index.md#store-operations](index.md#store-operations)).

| Op | Does | Who |
|---|---|---|
| `init <ref> [--generator G] [--param K=V]...` | create through a generator; prints only the public fields and the public file's path; `--generator` and `--param` only for a ref no slot derives ([index.md#store-operations](index.md#store-operations)) | operator or agent |
| `put <ref> --from-file F [--kind K] [--replace]` | import a value from a file, create-only unless `--replace`; an identical replace reports `unchanged` | operator |
| `get <ref> --to-file F [--mode M] [--owner U] [--group G] [--kind K]` | write the value to a new file | operator |
| `exists <ref>` | exit 0 when present, 3 when absent | anyone |
| `list [prefix]` | the refs under a prefix | anyone |
| `rm <ref>` | remove the ref and its public file | operator |
| `status [--remote]` | each provider's state | anyone |
| `check` | the findings of `Store.check`; fails when there is one | anyone |
| `import --map M --from DIR [--apply]` | migrate an old store ([Migration](#migration)) | operator |

## Rules

- **No value on argv, in a prompt or on stdout.** `put` and `import` read
  files; `get --to-file` is the one plaintext exit.
- **The operator's operations need a terminal.** `put`, `rm`, `import`
  (the dry run included: it reads every value of the old store) and every
  `--replace` refuse unless stdin is a terminal and the ref (for `import`,
  the site name) is typed back. The prompt shows no
  value. An agent has no terminal, so the only write an agent can make is
  `init` through a generator: the rule that an agent never handles a secret
  value is mechanical, not a convention.
- **`get --to-file` writes only a new file**, opened exclusive and without
  following a symlink, at the given mode (and owner and group, which need
  root). An existing path, a symlink or a device is refused, and so is any
  path below a directory that holds `.git`: plaintext never lands in a
  checkout, the site repository or any other.
- **One stderr line per call**: `secret <op> <ref> <outcome>`.

Exit codes are the table in the `fundament_secrets.cli` docstring: success,
failure, usage or refusal, missing, and store unavailable (locked, denied,
unreachable) are distinct. `status` of an unconfigured provider is a
failure, not "unavailable": the fix is a setting, not an unlock.

## Migration

`import` moves an old directory-of-files store into the site's store once,
driven by a map the operator writes. It needs the `import` extra (PyYAML),
because old stores are YAML.

```
fundament secret import --map migration.yml --from /srv/old-store
fundament secret import --map migration.yml --from /srv/old-store --apply
```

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
- Create-only: a present ref is skipped. A `public` row writes the site's
  public file; an identical file is skipped, a differing one refused.
- Every file under `--from` that no row maps is listed as `unmapped`.
- Without `--apply` it is a dry run that reports what it would write. A
  failed row fails the call after all rows ran.
- A parser's message is never echoed, because PyYAML quotes the offending
  line and that line may hold a value. A broken map is `<map>: not YAML`;
  a broken old-store file is `<map> row <n>: <from>: not YAML`; any other
  unexpected error of a row is reported by its exception type only. The
  import goes on with the next row.
