# ipa_group_pubkeys

An account's SSH key set is the keys of its group's enabled members, read over ldapi, written whole.

## Inputs

Realm, domain, admin password, account to group; all bound. Options: `meta/argument_specs.yml`.

## Traps

LDIF prints a non-ASCII value base64; `['']` is ipauser's idiom for remove-all. Without dependencies, so the people lifecycle can call it alone.
