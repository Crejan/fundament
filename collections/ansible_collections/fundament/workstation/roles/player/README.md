# player

The root daemon `player serve` of p-layer on the provider of a service of type `player`, in the
order of the tools' install document: the release through `fundament.linux.release_archive`
(refused when malformed before anything is installed; shared with the broker's role on one
host), `bin/player` to `/usr/local/bin` by content, the unit from the archive unchanged,
`/etc/p-layer.toml` with the keys the daemon reads (`socket`, `sample_interval`), validated by
`player check`, the unit enabled and started. One handler chain: restart, then `GET /api/host`
on `/run/p-layer/p-layer.sock` until it answers 200, else the host fails with the unit's journal.

Inputs: `player_release`, bound by `bind_player`; mechanism defaults for `sample_interval` and
the readiness wait.

Traps: the unit makes `/run/p-layer` and the daemon its socket (0666); the role states neither.
The optional hardening drop-in is not installed (it needs nesting in a container). The persons'
accounts are `local_accounts`' work. The service process (TLS, the broker) is not built yet.
