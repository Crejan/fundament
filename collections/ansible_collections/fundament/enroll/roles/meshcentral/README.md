# meshcentral

MeshCentral on the provider of a `remote-console` service: the out-of-band console of machines
with AMT, which have no Redfish BMC. Local accounts keep working beside OIDC, the break-glass while
the IdP is down.

Inputs: bound `meshcentral_hostname`, `meshcentral_acme` (the service's `tls: acme`),
`meshcentral_oidc_*` (from the site's IdP; the site admins are the holders of the entitlement
`remote-console-admin`, group `ent-remote-console-admin`, or a role that holds it); `meshcentral_version` with
`meshcentral_lock_dir`, `meshcentral_node_series`, `meshcentral_title`, `meshcentral_acme_cert_dir`.

Traps: runs as root, for 443 and the ACME key, largely symbolic to separate for a tool with
root-equivalent control over the hardware. The tree is what the lock names (`npm ci`) with
`files/meshcentral-google-groups.patch`, always applied: a release the patch does not fit without
fuzz, also one stated by `meshcentral_version` with `meshcentral_lock_dir`, is refused and the old
tree stays. `files/upstream/` holds the same change for upstream; the two patches change together.
The service cannot run npm, so no module is fetched at start and the web interface cannot update. At
its first start the service downloads the agent binaries the locked release pins from GitHub
releases; after that it asks GitHub for nothing: newer agents come with a new locked release. An
OIDC sign-in outside the admin group takes site administration from that account; under
`groups_api: google` only direct memberships count, and a failed group read counts as outside. The
certificate files arrive from the edge collection's delivery; the role only links them under the
names MeshCentral hardcodes. The inbound firewall is the host's flows, not this role's. Details:
`doc/enroll.md`.

The NodeSource repository's key is refused unless its text has the sha256 the role pins
(`meshcentral_nodesource_key_sha256`). A rotated key stops the run with both hashes: the pin is
updated after the new fingerprint is compared, never by switching the check off.
