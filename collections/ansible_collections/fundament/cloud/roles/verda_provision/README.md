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
