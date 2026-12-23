# ldap_client

On a site whose people live in a hosted directory: SSSD reads users, groups and SSH keys
live over the provider's LDAPS with the host's client certificate, caches them for offline
login, synthesises each user's private group (gid = uid), admits the groups the host's
classes name, serves keys to sshd through `sss_ssh_authorizedkeys`, creates homes through
`pam-auth-update` (GDM and sshd share the stack) unless /home is a share, and writes the
host's sudo grants as one drop-in validated by `visudo -cf`. Where a service of the host
reads user attributes (the booking service), InfoPipe serves it the mail.

After the online probe the run reports, one line per group the host admits or a grant names,
what the host and the directory hold of it, each line starting `ldap_client group:`: whether
`getent group` knows it (an unknown group admits no account on the host), the `gidNumber` the
directory gives it, read with the client certificate through `ldapsearch` (package
`ldap-utils`), and whether that number lies below `min_id` (SSSD ignores it), inside the uid range
(taken: a user may hold it) or above; then
one line for a search by the first number found. A probe, not a gate: an offline directory, no
permission to read groups, an empty answer or no `ldapsearch` yet is one line and fails nothing.

Inputs, bound by `bind_ldap_client`: URI, search bases, the first uid as `min_id` (no `max_id`: a
group's number is the provider's) and the last uid for the report, the slot
`host/<host>/ldap-client` ({certificate, key}; a host on a shared client reads that client's slot), access groups, grants, InfoPipe readers,
`ldap_client_mkhomedir` (false where a class of the host mounts a share at /home);
`ldap_client_offline_days` (default 30), `ldap_client_cache_timeout` (default 600).

Traps: the vendor's example sets `ldap_tls_reqcert = never`; here the server is verified. The login is
read from `posixUid`, the POSIX username, never from `uid`, which in Google's schema is the local
part of the person's primary address: a rename of an address must not rename a login. The provider
answers a search on `posixUid` (measured), but serves a POSIX account the onboarding wrote only where it
carries a `systemId`, else its own defaults: a person onboarded by an earlier release resolves by no login
until `identity.onboard` runs for them. The role asks for no person's login (no bound input names one), so
`getent passwd <login>` on the host is the check.
An empty access list denies (simple with no rule admits all). Group lookups need the
client's "read group information" permission, logins "verify user credentials" in every
unit read access covers, and changes there take up to a day. Groups without a POSIX gid
are skipped by SSSD, so a grant's group needs one at the provider; an unprivileged container maps
none of the provider's numbers, so a login there fails (`fundament check` says so). A suspended user is still found, with
nothing that says so: what ends key logins is losing the group or the key. `sshPublicKey` is set through the
vendor's admin API. Offline login needs one online login first. Root never asks SSSD. Debian's AppArmor
profile of SSSD enforces and does not name `/etc/sssd/ldap`: the role adds it to the profile's local file
and loads it, or SSSD cannot read the certificate and the domain stays offline.
sshd takes the keys drop-ins through `fundament.linux.sshd_service` (`sshd -t`, then a reload).
`commands: [ALL]` is sudo's own every command, carried by the alias as such.
