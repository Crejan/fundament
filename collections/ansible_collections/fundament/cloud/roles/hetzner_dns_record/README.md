# hetzner_dns_record

Sets one record set in a Hetzner DNS zone to one value, on the controller: the imperative path
`provision` takes for a cloud VM's dynamic public names where the `public-dns` provider's
driver is `hetzner`. Inputs: `meta/argument_specs.yml`. Trap: the whole set becomes the one
value; a dynamic name holds nothing else. `tasks_from: absent` deletes the set (no set is no error),
which `delete_cloud_vm` runs for each dynamic name of the host; `tasks_from: still_points` says in check
mode where a name points now.
