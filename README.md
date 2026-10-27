# fundament

Model-driven provisioning for a site. One model describes the site: its
network segments, hosts and their ports, the services they provide, the
identity realm, storage and policy. Modules read the model and derive their
own configuration from it: addresses, DNS, firewall rules, exports and
mounts, certificates, monitoring targets.

The product is customer-neutral. A customer site is its own repository
that pins a fundament release and holds the model data, the secrets binding
and the site documentation.

Precondition of the secret store on a controller that also runs agents:
the store checkout and the exported key live under a `secrets/` directory,
which the agent sandbox denies; it is the one thing that keeps agents out
of the store. The product repository itself has no directory of that name.
Mechanism: `doc/secret-store/index.md#the-agent-boundary`.

Status: the architecture is being built unit by unit. `CLAUDE.md` describes
the intended layout and the working rules; `make help` lists what exists.
