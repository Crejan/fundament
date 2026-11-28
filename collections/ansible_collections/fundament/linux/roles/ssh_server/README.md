# ssh_server

The sshd policy: `99-hardening.conf` (key-only, no agent or X11 forwarding, `-R` off),
the optional `01-allow-groups.conf`, `Restart=always` on the unit, a quiet login.

Inputs: `ssh_server_max_sessions` and `ssh_server_x11_forwarding` (class values),
`ssh_server_allow_groups` (per host), `ssh_server_boundary_extra` (class). Bound: the jump
hosts' addresses (class `bastion`), and from `policy.yml` the groups `ssh-forwarding-open`
and `ssh-forwarding-closed`.

Traps: drop-ins are first-match, so 99- yields to the gate's 05- and to pull_source's 50-,
which keeps the read-only pull accounts to local forwards from every source. `AllowGroups` without
root locks the converge out (refused). A blank Match term makes sshd reject the file.
`sshd -t` needs `/run/sshd`. Not on a hypervisor: its cluster tooling owns its sshd. A change
reloads sshd through `fundament.linux.sshd_service` after `sshd -t`; a Debian sshd on
`ssh.socket` is moved to `ssh.service` instead, since a reload there loses the socket.
