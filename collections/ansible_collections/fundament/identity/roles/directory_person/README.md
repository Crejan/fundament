# directory_person

One person's entry in the directory, from the model's row; run by the playbook `onboard`, never by a converge.

## Inputs

The admin password, the restored-copy flag, the IdP's recovery group and every enabled person (names, mail, uid pin, keys, the profile's groups, the ref of the first password), all bound; `directory_person_login` and `directory_person_seed_groups` from the playbook. Options: `meta/argument_specs.yml`.

## Traps

Every refusal (no row, restored copy, disabled or preserved entry, uid against the pin, a missing profile group) comes before the first write. Password, expiry, uid and groups are set only by the run that creates the entry: a re-run must not push the profile over membership curated by hand. The expiry is set after the password, which expires it; the IdP checks a password at the KDC, which refuses an expired one. The keys are the row's whole list, so a key added in the directory by hand is removed; a row without keys leaves them alone. `ipauser`'s query finds no preserved entry, hence `ipa user-show`.
