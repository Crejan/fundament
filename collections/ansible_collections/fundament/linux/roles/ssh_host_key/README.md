# ssh_host_key

The host's SSH host key from its slot (`host/<host>/ssh-host-key`): the private half
installed as `/etc/ssh/ssh_host_ed25519_key` by `fundament.core.secret_file` (keyed digest,
no content returned, written only on a difference), the `.pub` from the site's committed
half, a host certificate of a replaced key removed so `ssh_host_cert` reissues, and the
drop-in `02-host-key.conf` with the one `HostKey`, validated with `sshd -t`. After a full
`sshd -t` the handler reloads sshd, or restarts it where `ssh.socket` is active; `sshd -T` must
list this key only.

Inputs: bound `ssh_host_key_ref` (the slot ref, a pointer resolved) and
`ssh_host_key_public` (`ssh-ed25519 <key>`, refused while the half is not committed).

Traps: Ed25519 only. The other key files stay on disk untouched; sshd stops presenting them,
so a client pinned on the host's RSA or ECDSA line sees a changed key. A `HostKey` line in
the stock configuration fails the role rather than present an unpinned key; a stock
`sshd_config` without the `Include` of `sshd_config.d` fails it before the key moves. A dry run
reports the pending switch and skips the validation. Where `ssh.socket` (Accept=no) is active, as
on a fresh Debian 13 container, a reload kills sshd: its SIGHUP re-exec loses the socket systemd
handed it, exits 255 and is not restarted. The listener holds its keys in memory and hands them to
every session, so the key needs a restart there; systemd keeps the port through it.
