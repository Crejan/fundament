# opnsense_config_repo

The bare repository an appliance's os-git-backup plugin pushes to, on a dataset of its own, with
one account that can run one forced command.

Inputs: per host `opnsense_config_repo_dataset` and `_home`; bound push key (the public half of the
firewall's `config-push-key` slot), `_from` (its management address) and the kit prefix.

Traps: the export carries IPsec and CA private keys. The dataset must be in the backup chain, or
the export is hosted here and backed up nowhere. The plugin force-pushes, so the reflog is what
recovers a diverged history. `sharedRepository 0600`: receive-pack writes under the login umask.
The home stays root-owned, it holds the grant. Ownership is taken away with `go-rwx`, not set, or
every push reports a change. `safe.directory` goes through git: `ini_file` drops another entry.
