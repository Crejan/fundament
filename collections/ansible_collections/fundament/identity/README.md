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
| `step_ca` | `base`, predicate `ca_provider`, phase `service` | the online signer under the site CA (step-ca) |
| `approval_broker` | `base`, predicate `approval_broker_provider`, phase `service` | the approval tools' broker, its files and certificates |

| Playbook | Variables | What |
|---|---|---|
| `hbac_enforce` | `host` | disable `allow_all`, after a preflight |
| `issue_certificate` | `host`, `person` | issue a person's certificate |
| `rotate_certificate` | `host`, `person` | revoke a person's live certificates, then reissue |
| `restore_directory` | `host`, `archive`, `resolv` | restore a full archive on this server and repair it |
| `recovery_window` | `directory`, `idp`, `person`, `action` | open or close a person's passkey recovery window |
| `export_realm` | `host`, `dest` | read-only capture of the live realm |
| `onboard` | `person` | hosted-ldap: create the user at the workspace, its uid, POSIX account, keys, groups |
| `offboard` | `person` | hosted-ldap: suspend, drop the groups, sign out, end each service's sessions, revoke the person's certificates at the online signer |
| `ca_intermediate` | `days`, `renew_days` | mint or renew the online signer on the controller |
| `ca_root` | | re-issue a path-length-0 site CA root with path length 1 |
| `ca_revoke` | `serial` or `person` | revoke at the online signer |

Plugins: `workspace_person` (the onboard and offboard steps through the Admin SDK) and the lookup
`people` (`estate_persons` from the workspace), both on the controller with Google's own client.

What each role takes, its traps, and what a site provides: `doc/identity.md`. Paths are the product's
`doc/`.
