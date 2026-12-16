# ssh_host_key

The host's SSH host key from its slot (`host/<host>/ssh-host-key`): the private half
installed as `/etc/ssh/ssh_host_ed25519_key` by `fundament.core.secret_file` (keyed digest,
no content returned, written only on a difference), the `.pub` beside it (root 0644, from the
site's committed half; the approval tools' `setup --if-due` reads it from `8e88a2d` on), a host certificate of a replaced key removed so `ssh_host_cert` reissues, and the
drop-in `02-host-key.conf` with the one `HostKey`, validated with `sshd -t`. The handler is
`fundament.linux.sshd_service` (`sshd -t`, then a reload); `sshd -T` must list this key only.

Inputs: bound `ssh_host_key_ref` (the slot ref, a pointer resolved) and
`ssh_host_key_public` (`ssh-ed25519 <key>`, refused while the half is not committed).

Traps: Ed25519 only. The other key files stay on disk untouched; sshd stops presenting them,
so a client pinned on the host's RSA or ECDSA line sees a changed key. A `HostKey` line in
the stock configuration fails the role rather than present an unpinned key; a stock
`sshd_config` without the `Include` of `sshd_config.d` fails it before the key moves. A dry run
reports the pending switch, whether the key or only the drop-in would change, and skips the
validation and the one-key assertion, which would read the state before the run's own writes.
The listener holds its keys in memory: the key counts only once the reload re-executed it, which
on a Debian sshd that `ssh.socket` holds would lose the socket, so the `sshd` row moves it to
`ssh.service` first (the `sshd` README).
