# booking

The estate's booking service (`python/booking`, the wheel `make wheels` puts in `files/wheels`) on
its `cloud-booking` host: an environment under the kit's prefix (`envs/booking`, built by the
kit's own `env.yml`), `/etc/fundament-booking` (settings, account table, 0600 credentials),
`/var/lib/fundament-booking`, the node runtime it pushes, the CLI `fundament-booking` and the unit
`cloud-booking.service`.

Inputs: bound by `bind_booking` from the estate (account token, node key, notifier, group and
gid, registry rows, warm pool, timing, account table, tunnel, the mount the state lies on); the site sets only the tunnel peer's
public key, the login ssh tag and the chat options.

Traps: the socket is the only user surface; its mode is open, the caller is its peercred uid.
`config.toml` is world-readable and holds no secret. The service deletes only instances whose
description carries its marker and service id. A new build restarts the unit (the unit names
it); the account table alone reloads in place. On a directory or hosted-directory site the service reads
the group itself, at every poll and before every push: a person the directory removed or disabled is out
(a hosted directory states no disabled account: there it is the removal), a directory that does not
answer changes nothing (`doc/cloud.md`). `files/env` pins what `python/booking` pins and locks
the versions `uv.lock` locks (`make booking/lock`).
A missing `state.yaml` is an empty state: where `booking_state_mount` is set, the role refuses before
anything starts when it is not mounted and never creates the directory beneath it, and the unit requires
and asserts the mount at every start. Non-empty state owned by another account is refused (role and
`ExecStartPre=test -O`).
