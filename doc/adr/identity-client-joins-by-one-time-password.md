---
id: identity-client-joins-by-one-time-password
title: A realm member joins with its one-time password and the realm CA's public file, on the apt families
date: 2026-10-29
status: accepted
---

# A realm member joins with its one-time password and the realm CA's public file, on the apt families

## Context

The realm admin's password would be the widest secret any client run holds,
and an unattended join that fetches the CA unauthenticated trusts whoever
answers. Home text: `doc/linux.md`, "identity_client".

## Decision

No client reads the realm admin's password. The directory pre-creates and
arms each realm member's host entry; the client joins once with the host's
one-time password and the realm CA's public file as `--ca-cert-file`, never
force-joined. Without that public file the binding refuses the host. The
product's rows run the role on the apt families only, since the PAM files it
writes are Debian's; a site family runs it by `like` or `also_runs`.

## Consequences

- A half-failed enrolment is unenrolled by the role and joined again; a lost
  keytab or a consumed password is re-armed on the directory by the operator.
- Implemented in `fundament_model.bindings` (`bind_identity_client`,
  `_realm_ca_or_refusal`, `REALM_CA`), the `os` key of the `directory-client`
  rows in `python/model/src/fundament_model/catalogue/profiles.yml` and
  `collections/ansible_collections/fundament/linux/roles/identity_client/`.
