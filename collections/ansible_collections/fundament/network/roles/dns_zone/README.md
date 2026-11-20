# dns_zone

Serves the host's `dns-zone` services with NSD, authoritative only, on the services' addresses
alone. Each zone has a settings file and, for a cloud source, its account token under
`dns_zone_config_dir`; its sync job (`fundament-dns-zone-sync <service>`, a kit program the
model schedules through `monitored_job`) runs the source adapter, writes the zone whole after
`nsd-checkzone` and reloads it with `nsd-control`.

Inputs, bound by `bind_dns_zone`: `dns_zone_zones`, `_listen`, `_token`, `_nameserver`,
`_kit_prefix`; paths as defaults.

Traps: the role owns `nsd.conf` whole (`nsd.conf.d/*.conf` stays included). A zone without a
file is not loaded, so the role writes an empty one once; the first sync replaces it. An
adapter failure or an empty answer after records keeps the last good zone and fails the job,
which the stale-job alert reports. A removed zone leaves its files behind.
