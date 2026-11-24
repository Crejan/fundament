# player

The root daemon `player serve` of p-layer on the provider of a service of type `player`, in the
order of the tools' install document: the release through `fundament.linux.release_archive`
(refused when malformed before anything is installed; shared with the broker's role on one
host), `bin/player` to `/usr/local/bin` by content, the unit from the archive unchanged,
`/etc/p-layer.toml` with `socket` and `sample_interval` (the reader accepts six keys, of which `socket`, `listen` and
`sample_interval` take effect; `listen` is left out, so no TCP listener opens), validated by
`player check`, the unit enabled and started. One handler chain: restart, then `GET /api/host`
on `/run/p-layer/p-layer.sock` until it answers 200, else the host fails with the unit's journal.

Inputs: `player_release`, bound by `bind_player`; mechanism defaults for `sample_interval` and
the readiness wait.

Traps: the release is built from the tools' commit the site pins, `ccc563d` or later (the name
rule both sides enforce); `BUILD-INFO` and `player --version` ("built from <commit>") show it,
but the role decides by the sha256 alone, so the operator checks the commit once when building
and stating the release. The unit makes `/run/p-layer` and the daemon its socket (0666); the role states neither.
The optional hardening drop-in is not installed (it needs nesting in a container). The persons'
accounts are `local_accounts`' work. The service process (TLS, the broker) is not built yet.
