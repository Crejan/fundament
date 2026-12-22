# A host's firewall admits only what the model states

After a converge, the ufw rules a host holds that the product wrote are those the model states for
it; a rule the product wrote and the model no longer states is deleted from ufw's list and from the
live chain.

## Decided

By the operator, on 2026-12-22: yes, this is an invariant of fundament. The lock is the applied rule
set the model derives
([the ADR](../doc/adr/firewall-rules-derive-from-the-model.md)); this property is that a host holds
that set and none the product wrote earlier.

## Check

The test `tests/core/test_ufw_base_live.py::test_a_hosts_firewall_admits_only_what_the_model_states`,
with its namespace script `tests/core/ufw_base_namespace.py`, in the landing group `live_ufw_rules`
(`tools/landing.toml`). It runs in `make check`, and in `make check/landing` where a change touches
the `ufw_base` role or the test's own files.

## A hit

A red test is a fault in the change, not in the check: it holds the landing of a change that
touches the property, and the change is repaired. The check is not edited to pass.

## What it covers

- Against the guest's own `ufw` and `iptables` in a user and network namespace: a rule the role
  wrote (it carries the mark in ufw's comment) and the inputs no longer state is gone from ufw's
  list and from the live chain after the run.
- An unmarked rule of an older release that the inputs state is marked in place, and the ssh accept
  is never missing.
- A dry run changes nothing and prints what the run does; a second run changes nothing.
- Inputs without the ssh accept are refused before any change.

## What it does not cover

- Unmarked rules that the model does not state (an operator's rule, another role's, a rule of an
  older release for a flow that has gone): they are listed in the run's output, never deleted, and
  outside the property.
- A host that holds rules of releases older than the one that introduced the mark, beyond the cases
  the test seeds, and a real host's own ufw state.
- A converge started from an address that only a rule the model dropped admitted.
- The firewall appliance: its rule set is not covered by this property.
