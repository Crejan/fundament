# fundament.identity

The server side of the realm: the directory, its certificates, the access exporter and the
identity provider. The client side is `fundament.linux` (`identity_client`, `login_gate`,
`ticket_sync`, `ca_trust`); both bind to the same model entities (`identity.yml`). Options of
each role: `ansible-doc -t role`; bound options: `meta/fundament.yml`.

A host joins the rows with a class: `directory-server` for the provider of the `identity` service,
`idp-server` for the provider of the `idp` service. A directory's provider is no realm member.

| Role | Row | What |
|---|---|---|
| `freeipa_server` | `directory-server`, phase `identity` | the realm, policies, accounts, members, HBAC, firewall pin, web certificate |
| `ipa_group_pubkeys` | `directory-server`, phase `identity` | accounts' key sets from their groups |
| `ipa_cert` | `directory-server`, phase `identity` | certificates from the realm's CA, into the store |
| `ipa_access_exporter` | `directory-server`, phase `observe` | access state as metrics |
| `keycloak` | `idp-server`, phase `service` | the engine and its realm |

| Playbook | Variables | What |
|---|---|---|
| `hbac_enforce` | `host` | disable `allow_all`, after a preflight |
| `issue_certificate` | `host`, `person` | issue a person's certificate |
| `rotate_certificate` | `host`, `person` | revoke a person's live certificates, then reissue |
| `restore_directory` | `host`, `archive`, `resolv` | restore a full archive on this server and repair it |
| `recovery_window` | `directory`, `idp`, `person`, `action` | open or close a person's passkey recovery window |
| `export_realm` | `host`, `dest` | read-only capture of the live realm |

The collections it calls beyond the product's: `freeipa.ansible_freeipa`, `community.general`,
`community.postgresql`, `ansible.posix` (`galaxy.yml`).
