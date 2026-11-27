# log_pull

Mirrors the logs of hosts that cannot forward, into the archive. The serving half is
`pull_source`; the rsync the program dials is the host core library's (`fundament_host.pull`),
which the vulnerability scan's inventory pull shares.

Inputs: `meta/argument_specs.yml`. Bound from the model: `log_pull_kit_prefix`, `log_pull_metrics_dir`, `log_pull_sources`, `log_pull_key_ref`.

Traps:

- The key is pinned on the far side to a read-only rrsync in one directory.
- An unanswered keyscan is the first proof the path is not open yet.
- Two sources under one name would make the exporter drop the whole textfile.
- The settings ask for `inplace`: promtail tails the inode, and a rename reads as a rotation.
