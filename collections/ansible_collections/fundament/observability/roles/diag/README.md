# diag

Installs the released diag package and wires its dispatcher.

Inputs: `meta/argument_specs.yml`. Bound from the model: `diag_kit_prefix`, `diag_uv_bin`, `diag_textfile_dir`, `diag_account`, `diag_nouns`, `diag_identities`, `diag_key`, `diag_from`, `diag_expiry_days`.

Traps:

- An empty diag_wheel skips the role and says so: the site has not chosen a release.
- The sshd checks come first: a failed check leaves nothing behind.
- A forced command has nobody to answer a prompt: the account must be publickey-only.
- The key line is root's, never in the account's home; its private half stays with the operator.
