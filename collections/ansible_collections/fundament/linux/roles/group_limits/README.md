# group_limits

The resource limits the entitlements in force on a host bring to their groups:
`/etc/security/limits.d/90-fundament-groups.conf`, one `@<group> - <limit> <value>` line per
stated limit (soft and hard), removed when `group_limits_groups` is empty. The input is bound
from `entitlement_effects`, on a directory or hosted directory site with the same row for each
role that holds an entitlement's group; the row runs where a `limits` effect lands, on the apt family.

Traps: pam_limits applies the lines at the next PAM session (a login, `su`, the systemd user
manager's start), never to a running one or to a system unit, which takes `LimitRTPRIO=` and
the like. A host that loses its last limits effect no longer runs the role and keeps the file
until a run with an empty list removes it: a `player` provider converged while the player's
entitlement brought limits, with no other limits effect, keeps its `@ent-rt-tuning` lines until
`/etc/security/limits.d/90-fundament-groups.conf` is removed by hand. In an unprivileged container no session can raise a
hard limit over the container's own.
