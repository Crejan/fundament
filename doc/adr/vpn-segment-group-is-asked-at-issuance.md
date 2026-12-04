---
id: vpn-segment-group-is-asked-at-issuance
title: A VPN segment's group is asked when a certificate is issued, and a certificate opens only its segments' pools
date: 2026-12-04
status: proposed
---

# A VPN segment's group is asked when a certificate is issued, and a certificate opens only its segments' pools

## Context

A vpn segment names `members`, an identity group
([../model/people.md](../model/people.md#vpn-identities)). The context describes the product as
read on 2026-12-04 at commit 369fd70c; "today" means that state.

Today:

- **Off a local site nothing reads the group.** `people.vpn_identities` gives no persons on a
  directory or hosted directory site, and `people.vpn_identity` then admits every enabled row of
  `persons.yml` as soon as any segment has members. The controller's signing (`site_ca_sign`
  with `person`) and the signer's list (`ca.admitted`) both use it. The signer's IdP client asks
  for no group claim (the `sso` block of type `ca`), and its template (`vpn-client.tpl`) reads
  the list and the token's mail only.
- **On a local site any segment counts.** A person whose row holds the group of any segment with
  members is admitted, a WireGuard segment's among them, whichever segment takes the certificate.
- **One IKEv2 connection serves every IPsec segment of an appliance** (`opnsense.ipsec`): the
  pools are listed together, the remote authentication names the authority and no identity, and
  a client takes an address from the pools in order. A member of the users' group can get an
  address of the admins' pool, and every appliance accepts every certificate of that authority.
- **Four ways give a person a certificate**: the controller play `network.vpn_client_cert`; the
  signer's `login` provisioner; step-ca's renewal with the certificate itself; and, decided on
  2026-11-30 and not built, the signing of a request that travels in the person's enrolment.

Decided on 2026-11-30 and not built either, called **the VPN CA work** below: persons' VPN
certificates get a root of their own with the online signer under it, the IKEv2 responder
accepts that root alone, revocation reaches the appliance, the key is made on the person's
machine and the request is signed at enrolment, where "login, mail and admission come from the
model", for 60 days with a renewal at 40; after a full expiry the person enrols again. On a
directory or hosted directory site the model holds no memberships, so built as written the
signing at enrolment would admit as today.

## Decision

### The operator's decision, 2026-12-04

The question as it was put (Q2, option a):

> Asked at the moment of issuance: at the directory or at Google for vpn_client_cert and for the
> signing at enrolment, through the groups in the token at the sign-in to the signer with an own
> IdP. A site hosted at Google then has no sign-in at the signer.

The answer, in the operator's words; what stands in brackets replaces a name:

> Q2 a, and no interim at all: neither a refusal nor a doc line for the meantime, since nothing
> is rolled out yet; the check at issuance comes before any VPN goes live. Draft first, built
> with [the VPN CA work] as you proposed. Two additions. (1) Pool separation goes into the draft:
> the connection of the product does not tell pools apart, while the hand-made firewall at [one
> site] has connections of their own for admins ([two connection names]).

So there is no interim state: until the build nothing refuses and no page is changed for it, and
no VPN goes live before the check at issuance is built.

Everything below is proposed. This record builds nothing.

### 1. A certificate is for segments

- A segment **takes certificates** when it is a vpn segment with `members` whose gateway row
  lies on an `ipsec` interface of an appliance (`opnsense.ipsec_segments`). The members of any
  other segment admit nobody to a certificate. On a site whose appliance keeps hand-made IPsec a
  segment counts by the same row.
- A certificate **names the segments it is for** ([section 4](#4-pools)). Each is asked on its
  own, for that segment's group, at the moment of issue. A segment whose group does not hold the
  person is not named. A person no segment admits gets no certificate.
- One certificate names every segment that admits the person then.
- The conditions of today stay beside the group: an enabled row of `persons.yml`, and the login
  and mail from the model.

### 2. A role that holds the segment's group

[roles-and-entitlements-follow-one-naming](roles-and-entitlements-follow-one-naming.md),
proposed, lets a role hold a group (section 3; Q4 and Q5 there are open). The check asks for
**the groups that stand for the segment's members**: the group itself and every role that holds
it. A member of any of them is admitted to the segment. This answers that record's table row
"VPN segment members".

| Under that record | The check |
|---|---|
| Q4 (a), grant, on a directory or hosted directory site | asks the group and each holding role: one read of the person's groups at a directory, one question per group at Google; the signer's template lists them all |
| Q4 (b), nest | asking the segment's group is enough where the identity system answers for indirect members |
| derived memberships on a local site | nothing of its own: the model's person already has the group |
| Q5 (b), a role holds entitlement groups only | a segment whose `members` is a plain group cannot be held |
| `holds` not built, or the record rejected | the group alone |

A **membership** is what the identity system states as one, direct or indirect: the directory's
`memberOf`; the token's claim, which the IdP reads from `memberOf`; Google's `members.hasMember`,
which counts nested members within one domain and answers an error for a nested member of
another [1]; on a local site the person's row. The realm CA's `requires_group`, direct members
only, belongs to another certificate and does not change.

### 3. What is asked, of whom, and what happens without an answer

| Way | Directory, own IdP | Hosted directory | Local |
|---|---|---|---|
| controller (`vpn_client_cert`) | the directory server, in a play before the signing: the person's `memberOf` and `nsAccountLock`, read over ldapi as root on that host, as the offboarding reads the entry. No admin password and no ticket; the credential is the controller's login to the directory host | Google's Admin SDK, `members.hasMember` per standing group (`hosted.group_mail`) for the person's address (`hosted.primary_mail`), from the controller with the provider's admin key `site/provider/<hosted-ldap>/admin-key` acting as its `admin_email`. The delegation the people plays need already covers the call [1] | nothing is asked: the person's row |
| signing at enrolment | the same question, asked by `fundament person enrol` before it writes anything | the same | the person's row |
| sign-in at the signer (`login`) | the groups in the token: the signer's client gets the IdP's `groups` claim, and the template names a segment only where the claim holds one of its standing groups. The signer gets no directory credential | **none**: no `login` provisioner derives | as today: the site's issuer proves the mail; the template takes each segment's persons from a list the converge renders |

A directory site that signs in at an external issuer has no own IdP, so it has no sign-in at the
signer either. The same holds for a hosted directory with an issuer in front of Google that
states groups: the decision names the own IdP.

Without an answer nothing is issued, and no earlier answer is kept or reused:

| What happens | Result |
|---|---|
| the directory server or Google is not reached, or answers with an error | the run fails, naming whom it asked; nothing is signed or written. A certificate already at `dest` stays as it is |
| hosted: no admin key in the store, or no `admin_email` on the provider | refused, naming the slot or the field. The key, optional today, is needed for every VPN certificate |
| the person has no entry or user there, or the directory entry is locked | refused. A hosted directory's suspended state is not read ([hosted-directory-access-ends-by-membership-and-key](hosted-directory-access-ends-by-membership-and-key.md)): membership decides |
| one segment's question is not answered and another's is | the whole issue fails; no certificate for part of the question |
| enrolment, no answer | `person enrol` changes nothing and keeps the invitation's code, so the same file is taken again |
| enrolment, a clear answer that no segment admits the person | the four approval keys are written as today; no VPN certificate, and the run says so |
| sign-in: the IdP or its directory is down | no token, no certificate |
| sign-in: a token without the claim, or without a standing group of any segment | refused |

**The signing action itself demands the answer.** Off a local site `site_ca_sign` with `person`
refuses without the holder's answer, so no other play can sign by leaving the question out. This
guards against a forgotten question, not against whoever runs the controller: that person holds
the CA key.

**How current the answer is.** The controller reads the directory or Google at the moment. The
IdP caches a federated user for up to `keycloak_federation_cache_lifespan` (3600 seconds unless
the site sets another), so by reading, a token can still name a group for that long after the
membership ended. A local site's change reaches the signer's list at the signer's next converge,
and the controller with the model it loads.

**What a hosted directory site loses:** the sign-in at the signer, so no first certificate on the
person's own and no new one by signing in after an expiry; the signer's OAuth client and its
secret slot; `fundament ca client-config` names no person provisioner. A certificate comes from
the enrolment, which needs the approval broker and a pinned `pledge` release as every invitation
does, or from the controller play on a site without a signer, since the VPN CA work lets the
controller sign no person's certificate where a signer exists. A hosted site with a signer and
no approval broker therefore has no way to a person's VPN certificate. The signer still renews
and serves the revocation list.

**What a local site does:** nothing new is asked and the sign-in stays. The check becomes one per
segment: a person whose row holds no standing group of a segment that takes certificates gets
none, even where it holds the group of another vpn segment.

### 4. Pools

A check at issuance separates nothing while one connection serves two pools. The gateway has to
tell from the certificate which segments it is for.

The operator's pointer: a hand-made appliance at one site has connections of their own for
administrators. Its configuration was **not read**; it is not available where this draft was
written. What the options say of an appliance comes from the product's code, OPNsense's model
and strongSwan's documentation and source.

| Option | Asks of the appliance | Asks of the certificate | Asks of the VPN CA work | Judgement |
|---|---|---|---|---|
| **A. A connection per segment, matched on an identity per segment** | one connection per segment with its own pool, local and remote authentication and child; the remote authentication gets an `id` pattern, a field of OPNsense's model [2] | one mail-form name per admitted segment, beside the person's mail | the signer's template and the controller write the names; the client sends one as its identity; a person of two segments has two VPN profiles | recommended |
| B. A connection per segment, matched by the issuing authority | `cacerts` per connection, a field used today | nothing; the issuer is the segment | an intermediate per segment, while the signer's configuration names one certificate and key: a signer per segment | rejected: one online signer is decided |
| C. A certificate policy per segment | strongSwan has `cert_policy` [3]; OPNsense's model of a remote authentication has no such field [2] | a policy identifier per segment | identifiers to allot and write | not possible over the appliance's API |
| D. A part of the subject, matched by a name pattern with wildcards [3] | the `id` field with a distinguished name | a subject part per segment, several in one name for several segments | the client would send its subject as identity; whether macOS does is not verified | not recommended |
| E. A connection per segment, told apart by the server name the client dials | a connection per segment with its own local `id`, a public name each | nothing | a profile per segment | separates nothing alone: the client chooses what it dials, and any certificate of the authority passes |
| F. A connection per segment listing the admitted persons | identities written per person at every converge | nothing | a list of members at converge | a second copy of the memberships, stale between converges: the way the operator did not choose for the check |
| G. One IPsec segment per appliance, a second refused at load | nothing | nothing | nothing | separates nothing between two appliances; a site with two segments on one loses one |

**A in detail** (Q1):

- The name is `<login>@<segment>.vpn.<base domain>`, an e-mail form name in the certificate's
  alternative names. It is no mailbox. The person's mail stays beside it.
- The segment's connection accepts the identity `*@<segment>.vpn.<base domain>` under the VPN's
  authority, offers the segment's pool only, and carries the traffic selectors of that segment's
  policy only. The server's certificate, identity and public name are one for all.
- Why it holds, by reading: the identity a client authenticates with must be in its certificate
  [3]; the pattern matches an e-mail identity by its ending from the `@` on [4]; the responder
  switches among the connections that match the identity until one's constraints hold [5]. A
  certificate of the users' segment has no name of the admins' pattern, and the person's mail
  matches no connection.
- The load refuses a person's mail under `vpn.<base domain>`, which would be a segment's name by
  accident or on purpose, and an IPsec segment whose name is no DNS label.
- A certificate of one appliance's segment opens nothing on another appliance.
- The device sends the segment's name as its local identifier, one VPN profile per name. The
  site bundle's `vpn` member (`server`, `remote_id`, `client_ca`) can stay as it is for one
  appliance, since the names stand in the certificate. The approval tools build the profiles and
  need the certificate back; the sections of their formats that define the bundle and the request
  define no way back, and their VPN part is not built.

### Questions for the operator

**Q1. How does the gateway keep a person out of the pool of a segment that does not admit them?**
About: today one IKEv2 connection serves all IPsec pools of an appliance, so a member of the
users' group can get an address of the admins' pool. Where: `opnsense.ipsec`, section 4.
Options: (a) a connection per segment, matched on a name per segment in the certificate; a person
of two segments gets one certificate and a VPN profile per segment. (b) One IPsec segment per
appliance, a second refused at load; certificate and client stay, a site with two segments
gives one up or keeps it by hand, and every appliance still accepts every certificate of the
authority. (c) An authority and a signer per segment. Recommendation: (a). Consequence of (a):
the device's profile names the segment, which the approval tools have to write, and an
appliance gets one connection per segment instead of one. Blocked: the certificate and IKEv2
parts of the VPN CA work.

**Q2. What ends the renewal of a person who left the segment's group?**
About: the signer renews a certificate for its holder without asking for a group: step-ca's
check for it is that renewal is allowed and the certificate valid in time [6], and revocation
ends it. The renewal at 40 of 60 days is decided. A person removed from the group keeps
renewing until someone revokes. Where: the signer, `step_ca`.
Options: (a) renewal stays unasked, leaving a group is ended by `fundament ca revoke`, and the
certificate list of the VPN CA work (`fundament ca list`) asks the holder of the memberships for
each listed certificate and names those a group no longer admits. (b) No renewal for persons: a
new certificate is a new issue, a sign-in where the signer has one, elsewhere a new request
signed through an administrator, until an approval at the broker can do it; this changes the
decided renewal. (c) Renewal stays unasked and nothing names the case.
Recommendation: (a). Consequence of (a): until someone runs the list and revokes, the removed
person keeps the VPN. Of (b): every person without a sign-in needs an administrator every 40 to
60 days. Blocked: the renewal and the list of the VPN CA work.

**Q3. Which checks are durable?**
About: the checks the build writes. Where: the VPN CA work.
Options: (a) both of `a_person_outside_the_segments_group_gets_no_vpn_identity` (no way of issue
names a segment whose group does not hold the person, and none issues without the answer) and,
under Q1 (a), `a_certificate_opens_only_the_pools_of_the_segments_it_names` (the derived
connections); (b) the first alone; (c) none.
Recommendation: (a). Consequence: the second is a check of the derived items; that the appliance
enforces them stays a check by hand. Blocked: nothing; no test now.

## Consequences

### What the VPN CA work builds differently

1. **Model.** Admission is per segment that takes certificates. `vpn_identity` takes the holder's
   answer off a local site and refuses without it, and returns the segments that admit. One query
   gives the groups that stand for a segment's members.
2. **Enrolment.** "Login, mail and admission come from the model" holds on a local site only;
   elsewhere admission comes from the directory or Google. `person enrol` asks before it writes,
   and the two cases of section 3 (no answer; admitted nowhere) are its own.
3. **Controller.** `vpn_client_cert` reads the holder in a first play, and `site_ca_sign` demands
   the answer. Enrolment and play use one read per directory kind.
4. **Signer.** The `login` provisioner derives only on a directory site with its own IdP and on a
   local site. There, on a directory site, the type's `sso` states groups and the template names
   segments from the claim and refuses without it; on a local site the binding renders the list
   per segment. Elsewhere no client and no secret slot derive.
5. **Certificate and connections** (Q1 a). The names of section 4; per segment a connection, pool,
   authentications, child and traffic selectors; the one connection of today leaves the appliance;
   the two load refusals.
6. **ACME.** The signer's ACME provisioner issues nothing under the VPN CA; otherwise a
   certificate the responder accepts is to be had without any group being asked.
7. **Renewal and list** as Q2 decides.
8. **Pages and texts** that say the group decides, true once built and to be read again then:
   [../network.md](../network.md#vpn-client-certificates) (also the trap "who gets in"),
   [../identity.md](../identity.md#the-online-signer-step_ca),
   [../model/people.md](../model/people.md#vpn-identities) ("the converge expands it from the
   directory", which this record does not do), [../model/certificates.md](../model/certificates.md),
   [../model/segments.md](../model/segments.md#tunnels), [../core.md](../core.md#site_ca_sign), the
   `step_ca` README, the `site_ca_sign` module's text and the comments in `people.py` and
   `opnsense.py`.
9. **The approval tools** (a separate project) write one profile per name with that local
   identifier and receive the certificate. That work is theirs and has to be there before such a
   VPN goes live.

A hosted directory site keeps the admin key in its store for VPN certificates. A directory
server has to be reachable from the controller when a certificate is issued or a person enrolled.

### Not covered

- A certificate already issued when its holder leaves the group stays valid until it expires or
  is revoked. Nothing here revokes on a change of membership, and a live tunnel is ended by the
  revocation of the VPN CA work only. Renewal is Q2. The controller path on a site without a
  signer has no revocation today, and this record adds none.
- A certificate that names two segments names both until it ends, also when one group is left:
  revoking it ends both, and a new one names what still admits.
- A WireGuard segment's `members`: the product writes no peer of an appliance, so nothing of it
  enforces them.
- Connections made by hand at an appliance, and what a realm CA issues until the VPN CA work
  replaces both.
- Two appliances that terminate IPsec for one person's machine: the site bundle holds one `vpn`.

### Not verified

No step-ca, no appliance, no directory, no Google API and no Mac was run. The product was read at
commit 369fd70c; the site bundle and enrolment formats of the approval tools from their
repository on the same day; the third-party sources from their default branches and pages on
2026-12-04, not from the versions a site installs. Open until tried: that OPNsense writes the
identity pattern into its configuration as typed and its strongSwan selects the connection as
read; that macOS sends a profile's local identifier as its identity and holds two profiles to one
server; that the IdP's claim names indirect memberships; that the template reads the claim; that
a certificate signed at enrolment renews at the signer, which is the VPN CA work's to make so;
how long a change at Google takes to be answered.

1. Google, `members.hasMember`:
   <https://developers.google.com/workspace/admin/directory/reference/rest/v1/members/hasMember>
2. OPNsense, the model `Swanctl.xml`:
   <https://github.com/opnsense/core/blob/master/src/opnsense/mvc/app/models/OPNsense/IPsec/Swanctl.xml>
3. strongSwan, the options of `swanctl.conf` (`remote.id`, `local.id`, `remote.cert_policy`):
   <https://github.com/strongswan/strongswan/blob/master/src/swanctl/swanctl.opt>
4. strongSwan, `matches_string`:
   <https://github.com/strongswan/strongswan/blob/master/src/libstrongswan/utils/identification.c>
5. strongSwan, `load_cfg_candidates` and `update_cfg_candidates`:
   <https://github.com/strongswan/strongswan/blob/master/src/libcharon/sa/ikev2/tasks/ike_auth.c>
6. step-ca, `DefaultAuthorizeRenew`:
   <https://github.com/smallstep/certificates/blob/master/authority/provisioner/controller.go>
