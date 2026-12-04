# ipa_access_exporter

Exports group membership, account enablement, certificate expiry, CA and CRL state at scrape time, on the host kit's interpreter.

## Inputs

Bind, watched groups (each marked `watch` and the roles that hold it), scrape sources, kit
prefix; bound. Options: `meta/argument_specs.yml`.

## Traps

An LDAP failure fails the whole scrape with 500: an empty answer would read as everyone removed. A unit that reads active says nothing: the CA is probed over the path IPA uses. Certificates are read through openssl, cached per blob. The bind holds no role.
