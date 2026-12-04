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
`player-change` with it as member, the settings again with the change socket's keys, the host
key comparison, `/etc/player`, `/var/lib/player/used` (once, the account's, 0700),
`/etc/player/site-ca.pub`, `/etc/player.json`, `player service setup --if-due` as root, key and
certificate given to `player-svc`, `p-layer-agents.service` with the drop-in `tls.conf`,
`p-layer-agents-setup.timer` enabled and started. TLS is the host's pair from the site CA
(`fundament.linux.host_tls`): the key reaches the unit with `LoadCredential=` and the settings
name it under `/run/credentials/p-layer-agents.service/`; the certificate and the root the
broker is verified with are read in place. Two handler chains, the daemon's first: restart and
`GET /api/host` on the view socket; then `player service check` as `player-svc` in a transient
unit given the same credential (`/etc/player/check.json`, the settings but that path), restart,
`player service status` until exit 0.

Inputs: all bound by `bind_player` (release, host name, `url`, empty without a DNS name,
listener, broker address and name, the
CA's and the host key's public lines, `max_waiting`, `user_group`: the group of the
entitlement that brings `thread-scheduling` here, `ent-thread-scheduling-use` unless the site
maps it);
mechanism defaults for `sample_interval` and the readiness wait.

Traps: `user_group` empty, or a group the host lacks (on a local site, no local user holds it),
admits nobody, root included; a value that is no group name stops the daemon. The tools' secret
rule judges the credential systemd delivers (owner and mode, hand check H10,
`doc/model/approvals.md#hand-check-h10`); the check refuses it before a restart. The live host
key must be the committed half: the host's converge installs the slot key
(`fundament.linux.ssh_host_key`, phase `access`) before this role, which compares them before
setup and refuses with both fingerprints, so a `--tags` run that skips that role refuses here.
The key is copied only at the service's start: where `host.key`, `host.pem` or `ca.pem` is
newer than that copy (`fundament.linux.host_tls` wrote a pair earlier in the run), the role
notifies the service's chain, so the check comes first and the service restarts once;
`host_tls` restarts it only from its renewal hook, outside a converge and unchecked
(`host_tls_reload_renewal`). A file of the pair dated ahead of the host's clock restarts the
service at every converge until then. A renewed certificate under the same key is read again
within a minute. The hardening
drop-ins are not installed (they need nesting in a container). The timer renews the
certificate (30 days, at 10 left) without a restart. The release is built from the tools'
commit `cdf9039` or later, which knows `user_group`, `change_socket_account` and
`change_socket_group` and states in `BUILD-INFO`, per settings file, the keys it accepts
(`keys: player <path> <key> ...`). Before each write the role refuses a release without that
line for the file, naming the file and the floor, and a key the line does not list, naming the
key. At `cdf9039` the change socket answers `not_built` to every request, `player check`
prints one line about `user_group` (absent, empty or naming no group: nobody may change
anything) and exits 0, and a malformed non-empty group refuses the daemon's start. `url` and
`host_cert` (`/etc/ssh/ssh_host_ed25519_key-cert.pub`, from `fundament.linux.ssh_host_cert`) go
into `/etc/player.json` both or neither: only with a URL and a certificate of the live host key
valid now, else a line says why and the service enters itself in no broker's list, so no
person's pledge learns of it. A certificate the service's check refuses would stop the run
before phase `harden` renews it. On a first converge the certificate comes later in the run;
the next converge enters the service. A release whose keys line lacks the two (before
`06cd3b1`) is refused by name before the write. Order of runs:
`doc/model/approvals.md#the-order-of-runs`.
