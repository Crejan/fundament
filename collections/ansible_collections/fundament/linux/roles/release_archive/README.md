# release_archive

One checksummed release archive on the host, included by every role that installs from one
(`include_role` with its inputs as `vars`; no profile row). It refuses a malformed release,
copies the archive from the controller (`path`) or fetches it over https (`url`) into
`/usr/local/lib/releases`, checks the sha256 on the host, unpacks it once into the directory
named like the archive (`BUILD-INFO` marks it unpacked) and refuses an archive without the
members the caller names. `tasks_from: refuse` is the shape check alone, for a caller that
refuses before it installs anything else.

Inputs: `release_archive_release` (`path` or `url`, `sha256`), `release_archive_members`,
`release_archive_root`, `release_archive_via_controller` (the controller fetches an `url`, where
the host lacks the archive, and the host takes a copy). Sets `release_archive_new` and
`release_archive_unpacked`.

Traps: the archive's top directory must be named like the archive less `.tar.gz`. The caller
installs from the unpacked directory with its own tasks and handlers, and guards them in check
mode while `release_archive_new` holds (nothing is on the host then). Two roles on one host
taking the same archive share one copy and one unpack.
