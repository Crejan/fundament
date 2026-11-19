# user_scratch

A per-user scratch tree `/var/tmp/<user>` on the local disk, and the session's cache
variables pointed into it, so a network home carries the user's data only. A root hook at
session open (`pam_exec`, `/usr/local/sbin/fundament-user-scratch`) creates the tree; pam_env
sets the variables (`/etc/security/fundament-user-scratch.conf`); both are the pam-auth-update
profile `fundament-user-scratch`.

Inputs: `user_scratch_environment` (variable to path below the tree; empty: the tree's root
only, no variables), `user_scratch_path_variables` (whose `bin` a login shell appends to PATH).

Traps: `/var/tmp` is 1777, so anyone can create `<victim>` or plant a symlink before the
victim's first login, and the month-long sweep reopens that window. The hook trusts nothing it
did not create: a wrong type, owner or group/other-writable mode is renamed into
`/var/lib/fundament-user-scratch/stale` (root-only, outside `/var/tmp`, kept a week), and every
component is opened with O_NOFOLLOW. It runs on the distribution's python3, never the kit:
the variables point at the tree whether or not the hook ran. Tools that hard-code `~/.cache`
or the desktop editor's state under `~/.config` are not covered; a site links those itself.
