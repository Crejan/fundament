---
paths:
  - "model/**"
  - "collections/**"
  - "playbooks/**"
  - "python/model/**"
---

# Model first

The model is the one source of every fact about a site. Modules derive;
they never declare.

- **Declared once, derived everywhere.** Addresses, DNS names, groups,
  firewall rules, exports and mounts, scrape targets, certificate names,
  access rules: computed from the model by the query layer in the Python
  model package. A value that can be computed is never written a second
  time, not in a default, not in a template, not in a test.
- **Pure data.** Model files hold data, never templates or expressions.
  Derivation is Python, unit-tested, importable without Ansible. Filter
  plugins are thin wrappers over that package.
- **A role takes inputs.** Every role declares `meta/argument_specs.yml`
  and reads only its inputs. It never reads the model, `hostvars`,
  `groups` or another role's variables. The binding from model to role
  inputs lives in one place, the profile layer, and nowhere else.
- **Mechanism defaults only.** A role default is a timeout, a port the
  software itself defines, a retention count. Never a domain, realm, host
  name, address, segment name, pool, dataset, account or endpoint. A role
  that needs such a value declares it as a required input.
- **No names as switches.** No `delegate_to: <host>`, no `hosts: <name>`,
  no `when: inventory_hostname == ...`, no group used as a feature flag.
  Targets come from the model (the host that provides a service, the hosts
  with a profile); features are model attributes projected into groups by
  the inventory plugin.
- **Segments by role, not by name.** Code selects the management segment,
  the trusted segment, the PXE segment by their role tag in the model, never
  by a literal segment name.
- **Hubs take contributions.** A monitoring server, a dashboard set, a
  diagnostic dispatcher receive rule packs, dashboards and verbs from the
  domain that owns the mechanism. The hub knows no domain.
- **Ordering is declared once.** The profile table carries the phase of
  every role. No playbook and no comment is the second home of an order.
- **One concern per role.** A role that mixes a hypervisor baseline with
  site networking, or a desktop stack with a licence client, is two roles.
