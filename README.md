# fundament

Model-driven provisioning for a site. One model describes the site: its network
segments, hosts and their ports, the services they provide, the identity realm,
storage and policy. Roles take typed inputs the model derives: addresses, DNS,
firewall rules, exports and mounts, certificates, monitoring targets. A site is a
separate repository holding the model data, pinned to a fundament release.

## What is where

- [doc/model/index.md](doc/model/index.md) - the site model's mechanism: what the
  loader checks and what each query derives. Schema, every site file and field:
  [model/README.md](model/README.md).
- [doc/converge/index.md](doc/converge/index.md) - the operator's guide: `fundament
  converge`, the runner, the gate, site roles.
- [doc/secret-store/index.md](doc/secret-store/index.md) - the secret store, with
  [cli.md](doc/secret-store/cli.md), [ansible.md](doc/secret-store/ansible.md) and
  [providers.md](doc/secret-store/providers.md).
- [doc/core.md](doc/core.md) - the collection `fundament.core`: controller plugins and
  the converge playbook.
- [doc/cloud.md](doc/cloud.md) - the collection `fundament.cloud`: the provider driver, the
  public zone, the hub's firewall, the node image.
- [doc/storage.md](doc/storage.md) - the collection `fundament.storage`: pools, shares, backups,
  and what a site provides for them.
- [doc/workstation.md](doc/workstation.md) - the collection `fundament.workstation`: desktops, the
  GPU driver, DCV, realtime development.
- [doc/linux.md](doc/linux.md) - the collection `fundament.linux`: the host roles, the
  host kit and its programs.
- [doc/edge.md](doc/edge.md) - the collection `fundament.edge`: the reverse proxy, the ACME
  issuer and consumer, the static site portal.
- [doc/network.md](doc/network.md) - the collection `fundament.network`: pins, netplan, LLDP, PTP,
  tunnels, and the firewall appliance over its API.
- [doc/observability.md](doc/observability.md) - the collection `fundament.observability`:
  metrics, alerts, dashboards, logs, the diag wiring, and what a site provides.
- [doc/virt.md](doc/virt.md) - the collection `fundament.virt`: Proxmox nodes, LXC and
  KVM guests, Incus.
- [doc/identity.md](doc/identity.md) - the collection `fundament.identity`: the directory
  server, its certificates, the access exporter, the identity provider.
- [doc/enroll.md](doc/enroll.md) - the collection `fundament.enroll`: network boot, the
  autoinstall and its image builder, enrolment, first BMC setup, the AMT console.

## Using it

`make help` lists every target; `make sync` and `make check` set up and test a clone;
`make install` installs the CLI from the built wheels as a tool. `CLAUDE.md` holds the
working rules.

The product has one version, moved only by a release. A release is the tag `v<version>` on
`main`, set by the operator on the Mac with `make release` after a candidate passed
`make check`; a site pins the exact release and moves its pin by the notes of
[doc/operate/repin.md](doc/operate/repin.md), the changelog a site reads
([doc/operate/release.md](doc/operate/release.md)).

`make docs` builds the generated reference into `doc/generated/`, untracked: one page
per product role with its inputs from `meta/argument_specs.yml`, under
`doc/generated/reference/roles/` with an index at `reference/roles/index.md`, the
playbooks and the drift of the hand-written "What a site provides" tables, and the
concepts and ADR indexes. `make docs/check` builds it and, with `make docs/build`, the
product reference and a fixture site's tree with zensical in strict mode (a warning, such as
a missing anchor, fails, and so does a placeholder HTML swallowed), then lints the docs; the
warn findings go to `.cache/docslint/warn-report.md`. Both need the docratchet plugin's
checkout (`DOCRATCHET=<path>`, by default found beside `BEADS_DIR`) and the project
environment of `make sync`.

A site's interface is the `fundament` command, run in the site directory; from elsewhere
`--site DIR` names it:

```
fundament check                 # the load, the findings, the site roles, the release pin
fundament secret <op>           # the store
fundament converge              # the hosts, from a clean clone on main
fundament play <collection>.<playbook>
```

[doc/converge/index.md#the-commands](doc/converge/index.md#the-commands).

## On a controller that also runs agents

Two boundaries keep agents out of the secret store: every path the store trusts lies
below a `secrets/` directory under the passwd home, which the agent sandbox denies; and
no agent-written code runs in the process that holds the store, since `fundament
converge` runs only merged code from a clean clone on `main`. Mechanism and obligations:
[doc/secret-store/index.md#the-agent-boundary](doc/secret-store/index.md#the-agent-boundary).
