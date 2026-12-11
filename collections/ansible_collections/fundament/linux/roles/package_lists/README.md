# package_lists

The apt package lists before the first role of a run, in a check run too: refreshed where the
host has no list or they are older than an hour (module `fundament.linux.apt_lists`). It is the
one thing a check run changes on a host. No row of the profile table runs it: the converge's
tier plays do, whatever `--tags` selects, and the playbooks of `fundament play` that install.

Inputs: none.

Traps: a source that cannot be reached fails the task, in a check run and a real one, also
where a later role would replace that source (a site mirror). Proxmox's enterprise archive
alone is a warning, since `fundament.virt.proxmox` disables it later; for that reason a role
that runs before it asks for no refresh of its own (`update_cache`), and `base`, whose sources
changed, calls `apt_lists` with `max_age: 0`. dnf hosts need nothing.
A host without python3-apt gets the refresh, and its first `apt` task still fails a check run.
