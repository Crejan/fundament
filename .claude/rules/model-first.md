---
paths:
  - "model/**"
  - "collections/**"
  - "playbooks/**"
  - "python/model/**"
---

# Model first

The model is the one source of every fact about a site. Modules derive; they never
declare, because a value written twice drifts.

- **A role takes inputs.** It declares `meta/argument_specs.yml` and reads only its
  inputs and the host's facts, never the model, `hostvars`, `groups` or another role's
  variables: that is what lets one role serve two sites. The binding from model to
  inputs lives in one place, the profile layer.
- **Mechanism defaults only.** A role default is a timeout, a port the software defines, a
  retention count; never a domain, realm, host name, address, segment, pool, dataset,
  account or endpoint. A role that needs one declares a required input.
- **Pure data.** Model files hold data, never templates; derivation is Python in the model
  package, importable without Ansible; plugins are thin wrappers over it.
- **No names as switches.** No `delegate_to: <host>`, no `hosts: <name>`, no
  `when: inventory_hostname == ...`. Targets and features come from the model, and segments
  are selected by role tag, so a second site's names change nothing.
- **Ordering is declared once.** The profile table carries the phase of every role.
