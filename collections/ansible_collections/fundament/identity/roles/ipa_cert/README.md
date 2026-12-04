# ipa_cert

Issues declared server certificates at converge, and a person's through the playbook `issue_certificate`, into the store as `{key, certificate, ca}`. A PKCS#12 derives from that record at delivery (legacy 3DES and SHA-1 MAC, or macOS refuses it).

## Inputs

Declared certificates, user profile and its EKU, required groups (the profile's
`requires_group` and the roles that hold it); bound. `ipa_cert_force_issue` is a rotation's. Options: `meta/argument_specs.yml`.

## Traps

`ipa cert-request` refuses an rfc822Name other than the user's mail. An orphan guard refuses to stack on live certificates the store does not hold. A CA that cannot say whether a certificate is revoked stops the run. The first certificate is the proof of a derived profile.
