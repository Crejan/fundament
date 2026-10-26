# fundament

Model-driven provisioning for a site. One model describes the site: its
network segments, hosts and their ports, the services they provide, the
identity realm, storage and policy. Modules read the model and derive their
own configuration from it: addresses, DNS, firewall rules, exports and
mounts, certificates, monitoring targets.

The product is customer-neutral. A customer site is its own repository
that pins a fundament release and holds the model data, the secrets binding
and the site documentation.

Status: the architecture is being built unit by unit. `CLAUDE.md` describes
the intended layout and the working rules; `make help` lists what exists.
