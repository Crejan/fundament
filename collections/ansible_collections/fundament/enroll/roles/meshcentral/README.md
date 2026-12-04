# meshcentral

MeshCentral on the provider of a `remote-console` service: the out-of-band console of machines
with AMT, which have no Redfish BMC. Local accounts keep working beside OIDC, the break-glass while
the IdP is down.

Inputs: bound `meshcentral_hostname`, `meshcentral_acme` (the service's `tls: acme`),
`meshcentral_oidc_*` (from the site's IdP; the site admins are the holders of the entitlement
`remote-console-admin`, group `ent-remote-console-admin`); `meshcentral_title`,
`meshcentral_node_series`, `meshcentral_acme_cert_dir`.

Traps: runs as root, for 443 and the ACME key, largely symbolic to separate for a tool with
root-equivalent control over the hardware. npm installs once and unpinned, an upgrade is by hand.
Under `groups_api: google` the admin group matches nobody, and any OIDC sign-in outside the group
takes site administration from that account. The certificate files arrive from the edge
collection's delivery; the role only links them under the names MeshCentral hardcodes. The inbound
firewall is the host's flows, not this role's.
