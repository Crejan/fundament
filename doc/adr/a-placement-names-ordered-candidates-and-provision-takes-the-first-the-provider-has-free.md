---
id: a-placement-names-ordered-candidates-and-provision-takes-the-first-the-provider-has-free
title: A placement names ordered candidates, and provision takes the first the provider has free
date: 2026-12-15
status: proposed
---

# A placement names ordered candidates, and provision takes the first the provider has free

## Context

A real order was refused for capacity: the provider answered 503 `service_unavailable`
for one instance type in one location. The operator's words: "a host's placement can name a
set of acceptable instance types and locations, and provision takes the first combination that
is free at the provider", an order of preference the site states and not the cheapest, only the
first order chooses, a host that exists stays where it is with its volumes, the check run says
which combination it would take and why the others were not, and the location list is the site's
statement of where its data may lie, so nothing outside it is ever taken. `location: auto`
(the provider's price decides, any location) does not answer this. Home text: `doc/cloud.md`,
"verda_provision"; `doc/model/cloud.md`, "Cloud VM placement".

## Decision

A placement states either `instance_type` and `location`, one combination as before, or
`candidates`, an ordered list of rows `{instance_type, location}`, first row preferred. Both forms
in one placement, an empty list, a repeated row and `location: auto` in a row are refused at load.
The explicit list of pairs is chosen over two lists and a combining rule, so that the site reads
its order off the file and so does the check run.

Only an order chooses. `provision` finds the host at the provider by its name first, as before: an
instance that exists is reused where it is. Where a volume named like the host's own exists in a
location, only the rows of that location are eligible. An order walks the rows in the site's order and
takes the first the provider accepts; a capacity refusal moves to the next row, every other error stops
the run. When no row is free the run fails naming each row with the provider's answer and orders
nothing. Nothing outside the rows is ever ordered.

The check run reads the provider's availability and names one line per row in order, taken or not and
why, and that capacity can change before the order. The real run reports the row it took and the rows it
passed. A placement with `image: {template: ...}` takes rows of one location, since a template is a
volume in one location.

## Consequences

- A site that cares where its data lies states rows; `location: auto` stays for the bake target.
- The line a person confirms before a billable order names every row the order may take.
- The finding that an instance exists outside its rows is the check run's of `provision`: the model
  cannot know where an instance is without a provider call.
- Booking's bought nodes are not part of this; an estate could use the same rows later.
- Implemented in `fundament_model.load_cloud` and `fundament.cloud`'s `verda_instance` module.
