# Established tools fixes

Branch `agent/established-tools-fixes`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-29-established-tools.md](2026-10-29-established-tools.md).

## Change

Decision 62, six rulings: an imported key is one armoured block of the
slot's type and strength, a WireGuard key is canonical, the carried
`known_hosts` is read by exact host field, and the apt sources module's
floor is the oldest host's python3-debian. `fundament-secrets` 0.4.1,
`fundament-cli` 0.3.1 (on secrets 0.4.1).

## Decisions

1. **One armoured block and nothing else** (ruling 1). `SshKey.public_of`
   requires the value, after stripping, to begin with the BEGIN line and
   end with the END line, with no second marker; lines are split on `\n`
   only, so a CRLF file is refused, as `ssh-keygen -y` refuses it; the
   body is decoded with `b64decode(..., validate=True)` before
   `cryptography` reads the file, and `_embedded` parses that body.
   Reason: `cryptography` finds a block anywhere in the value and decodes
   it leniently, so text around the block or junk inside it was stored
   and delivered as the secret. Revises
   `2026-10-29-established-tools.md#decisions` entry 4: "a truncated or
   malformed file is refused" did not hold for text after the armour,
   which was accepted unless the block's base64 ended in padding; the
   build review's statement that leading or trailing text was refused
   was wrong for trailing text. An accepted import is stored normalised,
   the stripped block plus one newline (`Generator.stored`), not refused,
   because `ssh-keygen -y` refuses a file without its final newline or
   with blank lines before the block; the pair check and the public half
   are unchanged by it. Home:
   [../secret-store/index.md#the-pair-check](../secret-store/index.md#the-pair-check).
2. **The carried file by exact host field** (ruling 2, departure). An
   alias's lines are the lines whose first field is exactly the alias,
   each once, in file order; `merge_back` drops only those lines of the
   model hosts and keeps every other line as it was, a repeated one
   included: rewriting the operator's lines would be a migration shim. Marker
   (`@revoked`, `@cert-authority`), pattern and host-list lines are the
   operator's: carried untouched, never counted as a host's key.
   `ssh-keygen -F` and `-R` are gone from the runner and `KnownHosts`
   loses its `keygen` argument. Departure from the ruling, which kept
   `-F` with its output filtered: once filtered to the exact field, `-F`
   adds nothing, and `-R` cannot be confined, since it removes a
   host-list line that names the alias; `ssh-keygen` is therefore no
   longer a controller tool of the runner. A hashed (`|1|`) line names
   no alias the runner can read and no own hashing is written for it:
   while the carried file holds one, a host that would be `first-use`
   is reported `hashed-line-present`, since ssh may pin it through that
   line. Reason: `-F` returned marker,
   wildcard and multi-host lines for every alias they match, so they were
   trusted as that alias's key and re-appended once per alias, and the
   file grew without bound. Revises
   `2026-10-29-established-tools.md#decisions` entry 5 (searched and
   edited with `ssh-keygen -F` and `-R -f`). Home:
   [../converge/index.md#host-keys](../converge/index.md#host-keys).
3. **An import of the slot's type and strength** (ruling 3). `public_of`
   refuses a key of another type than the slot's `type`, and an rsa key
   below 2048 bits or with an exponent other than `SshKey.RSA_E`
   (65537), on every path. Reason: a weak or wrong key reached the slot
   unchecked; a generated key meets the bound by its parameters already.
   Home: [../secret-store/index.md#the-pair-check](../secret-store/index.md#the-pair-check).
4. **WireGuard canonical base64** (ruling 4). A value is accepted only
   when its 32 decoded bytes re-encode to it; trailing whitespace is
   allowed and leading whitespace refused, as `wg` reads a key. Reason:
   a non-canonical value was stored that `wg` refuses. Home:
   [../secret-store/index.md#generators](../secret-store/index.md#generators).
5. **python-debian floor 0.1.43** (ruling 5), the python3-debian of the
   oldest supported Ubuntu release. 0.1.43 does not import on the dev
   environment's Python, so it was checked on Python 3.10 with
   python-debian 0.1.43 from PyPI and ansible-core 2.17: `apt_sources`'
   deb822 reader refuses both repeated-field cases with "Duplicate
   field", and continuation lines, case-insensitive fields, `Enabled`, a
   stanza without `URIs` and several stanzas read as with 1.1.1. Reason:
   the module runs on the host's python3-debian, not the tests'. Home:
   [../base/base.md#reading-the-distributions-sources](../base/base.md#reading-the-distributions-sources).
6. **A line of another type holds no key** (ruling 6).
   `ssh_public_key` returns `None` when the words load as a key of
   another type than the line names: `cryptography` reads a certificate
   line as its plain key and an `sk-ssh-ed25519` line as `ssh-ed25519`.
   Such a line is no seed line and no fingerprint. Home:
   [../converge/index.md#host-keys](../converge/index.md#host-keys).

## Consequences

- An import of an rsa key below 2048 bits or with another exponent, of a
  key of another type than the slot's, of a key file with any text
  around the block or CRLF line ends, or of a non-canonical WireGuard key
  is refused; convert the file or generate a new key.
- An `@revoked` line in `<state>/known_hosts` is honoured by ssh, ignored
  by the runner. A host-list, pattern or marker line is never what a
  host's trust word rests on.
- `ssh-keygen` is no longer required on the controller. The manual
  reset `ssh-keygen -R <host> -f <state>/known_hosts` still needs it
  where the operator runs it, and also removes a host-list line naming
  the host.
- A host may be reported `hashed-line-present` while the carried file
  holds a hashed line; it is not in the first-use list.
- An imported OpenSSH key is stored as the stripped block plus one
  newline.
- Only a controller that ran `develop` at 82786e4 (never `main`) has
  marker, pattern and host-list lines multiplied in its carried file.
  ssh treats identical lines as one; the runner does not deduplicate
  them, by design, since it rewrites no line it does not own. To check
  a carried file once:

  ```
  sort <state>/known_hosts | uniq -d
  ```

## Open

- **Not verified**: python-debian 0.1.43 under the test suite (the model
  package needs Python 3.11 or later) and on a real host; the python3-apt
  one-line tests skip on a controller without it; ansible-lint beyond
  `make check`; the live sshd probe test (the sandbox refuses binding).
