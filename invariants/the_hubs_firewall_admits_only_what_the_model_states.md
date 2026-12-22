# The hub's firewall admits only what the model states

After a converge, the cloud hub's live filter tables and the rule files its boot restores hold the
rules the model renders for the hub and nothing else of the product's own; a rule an earlier release
added and the model no longer states is gone.

## Decided

By the operator, on 2026-12-22: yes, this is an invariant of fundament. The lock is the applied rule
set the model derives
([the ADR](../doc/adr/firewall-rules-derive-from-the-model.md)); this property is that the hub
holds that set and no older one.

## Check

The test `tests/model/test_model_hub_rules.py::test_the_hubs_firewall_admits_only_what_the_model_states`,
with its namespace script `tests/model/hub_rules_namespace.py`, in the landing group
`live_hub_rules` (`tools/landing.toml`). It runs in `make check`, and in `make check/landing` where
a change touches the hub firewall role, its filter plugin, the proxmox role's nat tasks, the
persisted-rules filter or the test's own files.

## A hit

A red test is a fault in the change, not in the check: it holds the landing of a change that
touches the property, and the change is repaired. The check is not edited to pass.

## What it covers

- Against real `iptables` and `ip6tables` in a user and network namespace, from filter tables that
  hold the rules of the old form (a flow, a scrape source and a forward the inputs no longer name,
  an IPv6 accept): one converge leaves the role's own chains as the inputs render them, and neither
  the live tables nor the files the boot restores hold a stale rule.
- A second converge changes nothing.
- Inputs with no accept for ssh over the tunnel are refused with the tables as they were.

## What it does not cover

- A real hub: the namespace has the guest's kernel and tools, not a rented machine's.
- The keep list of the hub's migration, which stays by design: the jump to the role's own chains,
  the fallback door's tagged rule, a jump to a chain another writer owns (a ban chain, say) and a
  rule on a container runtime's interface. They are the part of the tables outside the property.
- Rules of releases older than the old form the test seeds.
- The firewall appliance: its rule set is not covered by this property.
