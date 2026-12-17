# verda_provision

Creates or finds a Verda instance by hostname from the controller, records its public address
as the fact `verda_provision_public_ip` and adds it to the run. `tasks/absent.yml` deletes an
instance and its volumes. API logic: `plugins/module_utils/verda.py`.
In check mode with no instance it says what the real run would order; with an instance that is
not running it says its state, and starts and awaits nothing. Neither sets an address.

Inputs: `meta/argument_specs.yml`. Required: `verda_provision_token`, `verda_provision_hostname`.
The playbook `fundament.cloud.provision` binds the rest from the host's placement.

With `verda_provision_candidates` (the site's ordered rows, first preferred) a create takes the first
row the provider accepts: a capacity refusal moves to the next row, any other error stops the run,
and nothing outside the rows is ordered. Where a volume named like the host's own lies in a location,
only the rows of that location are eligible. An instance that exists stays where it is, even outside
the rows; the run says so and moves nothing. In check mode each row is one line: taken now, or not and
why (`no capacity now`, `the provider does not list this type`, not the location of the host's volumes).

Traps: the API says running before sshd answers, so a next play waits for SSH. Capacity refusals
are normal: autoselect walks past them and ignores type and location; an explicit type fails once.
The public address is recycled: never a model value, never a known-hosts key. Instance hostnames
are not unique at the provider, so idempotency is as good as the site's naming.
The image name is the provider's, as its API lists it (`Debian 13` for the plain Debian image).
A name it does not list fails the dry run too, with the names it does list. The host is reached as
root on `/usr/bin/python3`, for Debian and Ubuntu alike; the first real run shows both.

A short-lived host (`verda_provision_throwaway_host_key`, from the model's `presence: ephemeral`) is
born with a key of the controller's own: on a create the role makes an Ed25519 pair in
`verda_provision_scratch_dir`, sends the private half in the order's inline startup script,
removes its own copy once the order was made, and writes the public line for the host into
`verda_provision_carried_hosts` (the runner's copy of the carried file, merged back at the run's
end). An instance found is not touched and carries nothing. Traps: a host that answers before the
script ran presents the image's own key and is refused until it has; a run killed between the
order and the carried line leaves a host born with a key nobody carries.
