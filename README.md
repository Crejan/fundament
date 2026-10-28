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
two boundaries keep agents out of it. Every path the store trusts (its
checkout and git dirs, the controller settings file) is a real path under
home below a `secrets/` directory, which the agent sandbox denies; the
product's `.claude/settings.json` carries that deny, and a site repository
carries the same fragment. And no agent-written code runs in the process
that holds the store: agents work in worktrees, the operator merges, and
converge runs only merged code from the site repository's root
checkout on `main`; `fundament converge` refuses any other checkout and
loads no Ansible configuration from the controller. The
product repository itself has no directory named `secrets`. Mechanism and
obligations: `doc/secret-store/index.md#the-agent-boundary`; the converge:
`doc/converge/index.md`.

Status: the architecture is being built unit by unit. `CLAUDE.md` describes
the intended layout and the working rules; `make help` lists what exists.
