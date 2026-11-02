# Site neutral

The product names no customer in any form: no customer, organisation, site or person
name, no abbreviation or path derived from one, and no customer value (domain, realm,
address, network, VLAN, dataset, account, bucket, endpoint). Not in code, defaults,
templates, fixtures, tests, documentation, comments, commit messages, branch names or
agent memory. No absolute path under a home directory either.

Where a source has a name, the product has a model entity, a role input or a neutral
example. Examples use `example.org`, `192.0.2.0/24`, `2001:db8::/32` and a fixture site
whose names are obviously invented.

The token check enforces this from outside the product, on every write and commit. A hit
is fixed by renaming to the model entity or a neutral term, never by editing the list. It
catches names only: a bare address or dataset path is yours to see.
