# log_pull_source

The serving half of the log mirror: one forced-command key.

Inputs: `meta/argument_specs.yml`. Bound from the model: `log_pull_source_user`, `log_pull_source_dir`, `log_pull_source_key`, `log_pull_source_from`, `log_pull_source_expiry_days`.

Traps:

- rrsync is the whole access control: its absence stops the role.
- The home and the key line are root's: the account must not edit its own key.
- The read is proved at converge, not found out as a failed mirror an hour later.
