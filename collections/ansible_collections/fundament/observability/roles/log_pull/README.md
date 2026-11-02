# log_pull

Mirrors the logs of hosts that cannot forward, into the archive.

Inputs: `meta/argument_specs.yml`. Bound from the model: `log_pull_kit_prefix`, `log_pull_metrics_dir`, `log_pull_sources`, `log_pull_key`.

Traps:

- The key is pinned on the far side to a read-only rrsync in one directory.
- An unanswered keyscan is the first proof the path is not open yet.
- Two sources under one name would make the exporter drop the whole textfile.
