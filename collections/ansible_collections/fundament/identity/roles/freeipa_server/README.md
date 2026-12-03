# freeipa_server

The directory server: FreeIPA with its KDC, LDAP directory and CA, and everything converged on it.

## Inputs

Realm and server facts, policy tables, each host entry's SSH key, restored copy flag; all bound from `identity.yml` and the `identity` service. Options: `meta/argument_specs.yml`.

## Traps

Bootstrap on a restored copy invents a second realm, so it fails instead. A full backup stops IPA: the wrapper's trap restarts it. A grant or HBAC rule naming an account needs the account first. The CA's restored serial range collides: a copy issues nothing. HBAC enforcement is an action, with a preflight. On an LXC guest the node owns the name: its config hostname is the realm name, which PVE writes whole into `/etc/hostname` on this family and maps in `/etc/hosts` at every start, so the role writes no hosts line. A host entry holds the committed half of the host's key slot alone: a join publishes every key file of `/etc/ssh`, so it holds more until the directory's next converge; a new half the host has not installed yet makes realm machines refuse it.
