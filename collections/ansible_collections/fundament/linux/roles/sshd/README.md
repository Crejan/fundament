# sshd

sshd in the form Debian's package installs, before any role reloads it: on Debian an sshd that
systemd's `ssh.socket` holds moves to `ssh.service` (socket disabled and stopped, service enabled
and restarted) after `sshd -t`; elsewhere nothing moves. The row opens phase `access`, so a
host's first converge fixes the form even when no configuration changes. The mechanism is the
module `fundament.linux.sshd_service`, which every role that changes sshd's configuration runs
as its handler or task (`reload: true`): test, then move or reload (`doc/linux.md`, `sshd`).

Inputs: none.

Traps: on `ssh.socket` a reload's SIGHUP re-exec loses the socket (openssh 10.0, `Cannot bind
any address`, exit 255, no restart). ansible-core refuses `include_role` as a handler, hence a
module. Ubuntu's package runs sshd on its socket by design and keeps it; the RHEL family's
`sshd.socket` is off in its presets and not read. A unit that requires the socket brings it
back: the module fails. A failed move puts the socket back. A dry run warns and tests nothing.
