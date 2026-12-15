# ionos_dns_record

Upserts one record in an IONOS Hosting DNS zone from the controller: the imperative path for a VM's
fresh public address. The playbook `fundament.cloud.provision` calls it for the host's dynamic names.

Inputs: `meta/argument_specs.yml`. Required: token, zone, full name, content.

Traps: the caller guards the address (a public IPv4, the API's answer, never the connection address).
A record is updated in place; a second value at the name is not this role's.
`tasks_from: zone` only reads the zone with the token: what `provision` runs before it orders.
`tasks_from: absent` deletes the record, and no record is no error: `delete_cloud_vm` runs it for each dynamic
name of the host. `tasks_from: still_points` says in check mode where a name points now.
