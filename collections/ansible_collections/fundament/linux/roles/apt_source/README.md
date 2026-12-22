# apt_source

One apt repository as the product's deb822 file, included by every role that adds one
(`include_role` with its inputs as `vars`; no profile row). It reads `/etc/apt/sources.list`
and every `.list` and `.sources` under `/etc/apt/sources.list.d` (`fundament.linux.apt_sources`,
python3-debian and python3-apt), refuses an entry for the same URI and suite it cannot drop
alone (a link, a stanza with other URIs or suites) when it names another Signed-By, writes
`<name>.sources` with `deb822_repository`, then removes each other file holding only the
repository, comments out its line or sets `Enabled: no` on its stanza in a file holding others,
and removes a keyring only a removed file named (never one a package owns). The dry run shows
every file it would touch (`--diff`). `apt_source_changed` tells the caller to guard its install.

Inputs: `apt_source_name`, `_uris`, `_suites`, `_components`, `_types`, `_architectures`, and
`_key_url` (fetched as text, written to `/etc/apt/keyrings/<name>.asc` with `copy`, so a dry run compares it; `_key_sha256` pins the text, and a key that differs is refused before it is written, in a dry run too; without it the key is fetched unchecked and the run warns) or `_keyring` (a package's).

Traps: a vendor package that writes its own `.list` again (a cron job, a postinst) is retired on
every run; switch that off in the vendor's own default where it has one. Matching is by URI and
suite, never by file name. `/etc/apt/sources.list` is edited, never removed.
