# player

p-layer on the provider of a service of type `player`, in the order of the tools' install
document (section 10). The root daemon: the release through `fundament.linux.release_archive`
(refused when malformed, without the service's three units, or when `BUILD-INFO` does not list
`player` with the feature `service`, before anything is installed), `bin/player` and
`p-layer.service` unchanged, `/etc/p-layer.toml` (`socket`, `sample_interval`, `user_group`
where set; `listen` left out; `change_socket_account` `player-svc` and `change_socket_group`
`player-change` once both exist) validated by `player check`, the unit started. Before each
settings file is written, its keys are checked against the release (`tasks/keys.yml`). The service
`player service serve` beside it: `sudo`, `openssh-client`, the account `player-svc`, the group
`player-change` with it as member, the settings again with the change socket's keys, the TLS
stop, the host key comparison,
`/etc/player`, `/var/lib/player/used` (once, the account's, 0700), `/etc/player/site-ca.pub`,
`/etc/player.json`, `player service setup --if-due` as root, key and certificate given to
`player-svc`, `p-layer-agents.service` enabled, `p-layer-agents-setup.timer` enabled and started.
Two handler chains, the daemon's first: restart and `GET /api/host` on the view socket; then
`player service check` as `player-svc`, restart, `player service status` until exit 0.

Inputs: all bound by `bind_player` (release, host name, listener, broker address and name, the
CA's and the host key's public lines, TLS paths, `max_waiting`, `user_group`: the group of the
entitlement that brings `thread-scheduling` here, `ent-rt-tuning` unless the site maps it);
mechanism defaults for `sample_interval` and the readiness wait.

Traps: `user_group` empty, or a group the host lacks (on a local site, no local user holds it),
admits nobody, root included; a value that is no group name stops the daemon. Two steps on a
fresh guest: the first converge installs and starts the daemon without the change socket,
makes `player-svc` and `player-change`, rewrites the settings with the keys (the forced
handlers restart the daemon onto `/run/p-layer/change.sock`) and stops at the TLS files, naming
them; place them (key owned by `player-svc`,
0600), then converge again. The live host key must be the committed half: the host's converge
installs the slot key (`fundament.linux.ssh_host_key`, phase `access`) before this role, which
compares them before setup and refuses with both fingerprints, so a `--tags` run that skips
that role refuses here. A replaced
TLS pair is read again by the service within a minute; a replaced root needs
`systemctl restart p-layer-agents.service` by hand (the role cannot see either). The hardening
drop-ins are not installed (they need nesting in a container). The timer renews the
certificate (30 days, at 10 left) without a restart. The release is built from the tools'
commit `c481cb5` or later, which knows `user_group`, `change_socket_account` and
`change_socket_group`; at that commit the change socket answers `not_built` to every request,
`player check` prints one line about `user_group` (absent, empty or naming no group: nobody may
change anything) and exits 0, and a malformed non-empty group refuses the daemon's start. A
release from `cdf9039` or later carries `keys: player <path> <key> ...` in `BUILD-INFO`; every
key the role writes into that file must be listed, else the role refuses, naming the key, the
file and the floor. Without the line the release is taken to accept the keys of `ab530d0`
(`vars/main.yml`): an empty `user_group` is left out, a set one or the change socket's keys are
refused, so such a release stops at the latest at the second settings write. Order of runs:
`doc/model/approvals.md#two-converges`.
