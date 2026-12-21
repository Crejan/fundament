# Certificates and the CAs of a site

*Explanation.*

Which authorities issue certificates for a site, where each signing key lives, how a
certificate reaches what presents it, who trusts what, and what watches the dates. Every
site has its own CA ([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md));
the other issuers exist only where the site binds what needs them. A part of a site has no
CA at all ([part.md#no-ca](part.md#no-ca)). Terms: [terms.md](terms.md).

```mermaid
flowchart LR
  store[(secret store on the controller)] --- site[site CA, X.509 and SSH]
  store --- appr[approvals CA]
  store --- vpn[VPN CA]
  vpn -->|signs| sig[online signer, on the ca service's host]
  site -->|signs| leaves[host TLS and SSH host certificates, internal-ca services, appliance]
  sig -->|signs| short[short-lived VPN certificates of persons]
  appr -->|signs| ssh[broker and approval keys, SSH user certificates]
  realm[realm CA, in the directory] -->|issues| rc[realm and person certificates]
  acme[public ACME CA] -->|issues to the acme-issuer| pub[publications]
  prov[hosting provider] -->|issues| ext[tls: provider]
```

## The issuers

| Issuer | Exists on | Signs | The signing key |
|---|---|---|---|
| site CA, X.509 | every site, not a part | host TLS certificates, `tls: internal-ca` certificates, the appliance's IKEv2 server certificate | `site/ca/x509` in the secret store; read by `fundament.core.site_ca_sign` in the controller process, never by a host ([secrets.md#the-site-ca](secrets.md#the-site-ca)) |
| site CA, SSH | every site, not a part | SSH host certificates | `site/ca/ssh`, read the same way |
| VPN CA | a site with a vpn segment that takes certificates, or a `ca` service | persons' VPN certificates of the controller play, the online signer's certificate; the one authority the IKEv2 responder takes persons from | `site/ca/vpn`, read by `fundament.core.site_ca_sign` in the controller process, never by a host |
| online signer | a site that binds a `ca` service (step-ca) | persons' VPN certificates | `site/ca/intermediate`, written back to the store by the controller, installed on the signer's host ([../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca)) |
| approvals CA | a site that binds an `approval-broker` | SSH user certificates: the broker's key and the persons' approval keys | `site/ca/approvals`, pinned; it is no part of the site CA ([approvals.md#the-slots](approvals.md#the-slots)) |
| realm CA | a site with a directory | the certificates the directory issues: those `identity.yml certificates` declares, and persons' certificates | in the directory; the product never holds it, only the CA's public certificates ([loading.md#the-realm-cas-public-file](loading.md#the-realm-cas-public-file)) |
| public ACME CA | a site with an `acme` provider | the certificates of services with `tls: acme` | the CA's own; the site holds the DNS credential, on the issuer alone ([edge.md#tls-and-certificate-delivery](edge.md#tls-and-certificate-delivery)) |
| hosting provider | a service with `tls: provider` | what the provider serves | the provider's; the product signs and installs nothing |

The site CA and the realm CA are two authorities: a directory site has both, the realm's
for what the directory issues. Neither is the authority of a person's VPN certificate: that is
the VPN CA
([../adr/persons-vpn-certificates-have-a-ca-of-their-own.md](../adr/persons-vpn-certificates-have-a-ca-of-their-own.md)).

## What a certificate is for

| Certificate | Signed by | Which hosts or persons | How it arrives | Reference |
|---|---|---|---|---|
| SSH host certificate | site CA, SSH | every converged host | `fundament.linux.ssh_host_cert` signs the host key on the controller at converge | [../linux.md#ssh_host_cert](../linux.md#ssh_host_cert) |
| host TLS certificate | site CA, X.509; renewal by the controller | a host of class `tls-host`, an end of an `xprtsec` share, a provider of an approval service | the key is made on the host, `fundament.linux.host_tls` has it signed | [../linux.md#host_tls](../linux.md#host_tls) |
| service certificate, `tls: internal-ca` | site CA, X.509 | the service's providers, where the type says where a certificate is read | delivery `site-ca`: `fundament.edge.cert_receive` | [../edge.md#cert_receive](../edge.md#cert_receive) |
| service certificate, `tls: acme` | public ACME CA | a proxy for what it publishes, a service that publishes itself | delivery `share`, `push` or `self` | [Delivery](#delivery-of-a-service-certificate) |
| IKEv2 server certificate | site CA, X.509 | the appliance that terminates IPsec | the box makes the key and the request; the converge's `trust` area signs it | [../network.md#the-appliance](../network.md#the-appliance) |
| VPN client certificate | VPN CA, or the online signer under it | an enabled person a `vpn` segment that takes certificates admits ([people.md#vpn-identities](people.md#vpn-identities)) | without a `ca` service the play `fundament.network.vpn_client_cert`; with one, `fundament person enrol`, `fundament person vpn-cert`, or the signer's `login` provisioner on the person's device | [../network.md#vpn-client-certificates](../network.md#vpn-client-certificates), [../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca) |
| approval certificates | approvals CA | the broker and each certified person | `fundament.identity.approval_broker` signs on the controller | [approvals.md](approvals.md) |
| key certificate of a service for agents | the host's own SSH host key, no CA | a host that runs such a service | the tool's setup on the host, renewed by its timer | [approvals.md#the-site-file](approvals.md#the-site-file) |
| declared and person certificates | realm CA | a name of `identity.yml certificates`; a person | `fundament.identity.ipa_cert` mints into `site/certificate/<name>` at converge; `fundament play identity.issue_certificate -e host=DIRECTORY -e person=LOGIN` into `person/<login>/certificate` | [../identity.md#ipa_cert](../identity.md#ipa_cert) |

The SSH host certificate names the host's model name and every name that resolves to it
([names.md](names.md)); the host TLS certificate adds the host's DNS name as its subject
and, on a share server, the names its clients mount it by. A converged host's own SSH key,
as opposed to its certificate, is a slot the run pins
([inventory.md#host-keys](inventory.md#host-keys)).

## Delivery of a service certificate

A binding's `tls` says whether a service has a certificate at all: `none`, `acme`,
`internal-ca`, `provider`, or `{mode: acme, delivery: self}`. One certificate derives per
consumer host and mode (`edge.certificates`): its first name, every further name and
alias, and the units that reload.

| Delivery | When | How |
|---|---|---|
| `share` | the issuer is a container of a Proxmox node and the consumer a guest of that node | the issuer's store directory of that certificate is mounted read-only into the consumer |
| `push` | every other ACME consumer: the issuer is on an Incus host, a VM or a machine, or the consumer is elsewhere | the issuer sends key and chain to the account `cert-push` at its own converge |
| `self` | declared, `{mode: acme, delivery: self}` | the service obtains its certificate itself |
| `site-ca` | `tls: internal-ca` | signed on the controller at the consumer's converge |

The issuer neither issues nor pushes the certificate of a consumer that is `planned` or `parked`
([../edge.md#acme_issuer-acme_run_timer-acme_cert](../edge.md#acme_issuer-acme_run_timer-acme_cert));
a planned one keeps the receiving account and its rules, a parked one has neither.

A renewal by the public CA reaches a `push` consumer at the issuer's next converge, not at
the issuer's daily renewal run. A `push` or `site-ca` certificate is installed only where a
type the host provides has a `certificate` block (`{key, chain, reload}`); the product's
types with one are listed under [../edge.md#cert_receive](../edge.md#cert_receive).

## Public halves

The public part of a CA is a committed file of the site, read at load. A load does not need
one; a role that binds one refuses its host until the file is committed.

| File under `public/` | Holds | Written by |
|---|---|---|
| `site/ca/x509.pub` | the site root's certificate | the secret gate or `fundament secret init`; the operator commits it |
| `site/ca/ssh.pub` | the `@cert-authority * <key>` line | the same |
| `site/ca/vpn.pub` | the VPN CA's certificate | the secret gate or `init` |
| `site/ca/intermediate.pub` | the online signer's certificate | `step_ca` at converge, or `fundament play identity.ca_intermediate` |
| `site/ca/approvals.pub` | the approvals CA's key line | the secret gate or `init` |
| `realm-ca.pem` | the realm CA's certificates | the operator, copied from a directory server |

## Who trusts what

| Trust anchor | Installed on or handed to | By |
|---|---|---|
| site root | every host with a host TLS certificate, as `/etc/fundament/tls/ca.pem` | `host_tls` |
| site root; VPN CA and online signer where it takes persons | the appliance, as authorities without keys | `opnsense_converge`, area `trust` |
| site root | the approval broker's services and a person's machine | the approval roles and the site bundle ([approvals.md](approvals.md)) |
| VPN CA | the signer, as its root; a person's machine at `step ca bootstrap` | `step_ca`; `fundament ca client-config` |
| SSH CA | a person's machine that enrols with the approval broker; any other client's `known_hosts`, the line of `site/ca/ssh.pub` | the site bundle; otherwise by hand. The converge's own host key pinning does not use it |
| approvals CA | the services for agents and a person's machine | the approval roles and the site bundle |
| realm CA | realm members, by their join; a host outside the realm that talks TLS to the directory | `identity_client`; [`fundament.linux.ca_trust`](../linux.md#ca_trust) |
| public ACME CA | clients, by their own system trust store | nothing the product writes |

No product role adds the site root to a host's system trust store. A browser or a device
that is to accept a `tls: internal-ca` name has to be given the root by the site.

## Revocation

- A person's VPN certificate the controller signed (a site without a `ca` service) has no
  revocation: it stays valid until it expires.
- A host certificate of the site CA has a CRL the controller signs from the serials revoked in the
  site, `public/site/ca/revoked.txt`, which `fundament ca revoke --host <serial>` writes. Of the
  relying parties the product configures, two read it: the NFS servers over TLS, of which only the
  tlshd of Ubuntu 26.04 enforces it ([../storage.md#nfs_tls](../storage.md#nfs_tls)), and the
  approval broker, where the site's pinned pledge release states `reads_tls_crl: true`
  ([approvals.md](approvals.md#the-slots), [findings.md](findings.md#finding-tls-crl-release));
  every other host certificate stays valid until it expires.
- The online signer serves a CRL. The appliance's `trust` area imports it at each converge.
  `fundament ca revoke <serial|login>` revokes, takes the list to the appliance in the same
  run and ends the person's live tunnels; offboarding does the same; `fundament ca list` names
  every certificate of the signer that is valid
  ([../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca)).
- The directory revokes what the realm CA issued
  ([../identity.md#ipa_cert](../identity.md#ipa_cert)).

## Expiry and monitoring

| What | Watched by |
|---|---|
| SSH host certificates, host TLS certificates, the online signer's, the delivered service certificates (`share`, `push`, `site-ca`), the approval broker's and the persons' approval certificates, a Linux IKEv2 responder's certificate and its CRL | `fundament-cert-expiry` on each managed host, rule pack `certificates` ([../observability.md#certificate-expiry](../observability.md#certificate-expiry)) |
| the certificates on the directory's user and host entries, the realm CA, its CRL | the directory's access exporter, rule pack `directory-access` ([../identity.md#ipa_access_exporter](../identity.md#ipa_access_exporter)) |
| an appliance responder's IKEv2 server certificate and its copy of the CRL, the CA roots, the persons' VPN certificates the controller signs, certificates on people's devices, a certificate a service obtains itself or a provider serves | nothing reads them |

Renewal is mostly the converge's: a certificate signed on the controller is signed again
when a run finds it inside its renewal window. A site that converges a host less often than
that window lets its certificate lapse. What renews without a converge: the ACME
issuer's daily run, the timers of the services for agents and a person's device against the
online signer. The appliance's IKEv2 server certificate is valid 365 days and is signed again only by a
converge of the appliance that comes inside the last 30 days (`opnsense_converge_cert_days`,
`opnsense_converge_cert_renew_days`); a site that does not converge it for eleven months lets it lapse
with no alert. Rotating a certificate by hand:
[../operate/rotate-secret.md#a-certificate](../operate/rotate-secret.md#a-certificate).

## What a site states

- Nothing for the site's CAs: the site CA's two slots derive on every site, the VPN CA's
  where it is used. The operator commits the public halves once.
- `services.yml`: a binding's `tls`, publications, a `ca` service, an `acme-issuer`, an
  `approval-broker` ([services.md](services.md), [edge.md](edge.md)).
- `site.yml`: an `acme` provider ([edge.md#providers](edge.md#providers)).
- `hosts/<host>.yml`: the class `tls-host`, or a site class that implies it.
- `identity.yml`: `certificates` and the realm's `cert_profiles` on a directory site;
  `public/realm-ca.pem`.
- The store, where a `ca` service signs persons in at an external issuer: the id and the
  secret of the signer's client, `service/<service>/oidc-client-id` and
  `oidc-client-secret` ([idp.md#an-external-issuer](idp.md#an-external-issuer)).
