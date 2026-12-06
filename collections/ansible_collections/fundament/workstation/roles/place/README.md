# place

procession's `place` behind a gate on its host: the release, the dcv adapter's environment (host
library plus the pinned wheel of procession's binding), nginx and `oauth2-proxy-place`, the seat
account's key and the seats' host keys, and the import of the seats from the model.

Inputs: all bound from the `place` service, its publication, the site's issuer, the seats and the
metrics server (`meta/fundament.yml`); a host may set `place_oauth2_port`, `place_cookie_expire`.
Who administers `place` holds the entitlement `place-admin` (`ent-place-admin`); the gate admits its
group, and on a directory site the roles that hold it, without the publication naming them.
Mechanism and how a site models it: `doc/workstation.md#place`.

Traps: `place` believes any identity header sent over loopback, so only the gate's vhost sets them
and the host admits administrators alone. A claim restarts the display manager and waits, so the adapter's time limit stays above 100 s. `place` refuses
new `dcv` settings until the adapter has described itself: the import's check retries. A check run
imports nothing. Not run on a host.
