---
id: product-catalogue-ships-in-the-package
title: The product catalogue ships in the model package; hardware and CPU rows are site rows
date: 2026-10-27
status: accepted
---

# The product catalogue ships in the model package; hardware and CPU rows are site rows

## Context

The secret store's entry point receives only a site directory, so the
catalogue cannot be a path a caller passes. Customers run different hardware.
Home text: `doc/model/catalogue.md`, "Two layers" and "Hardware profiles are
site rows".

## Decision

The product catalogue (service types, classes, the profile table, operating
systems) is package data of `fundament_model`, read through
`importlib.resources`. The product ships the structure of a hardware profile
and of a CPU row and no row of either. The same split holds for guest images,
Proxmox storages and providers: entity and fields in the product, rows in the
site.

## Consequences

- `model/` keeps the schema only.
- A board two sites share is copied between their repositories, never hoisted
  into the product.
- Implemented in `fundament_model.catalogue`: `PRODUCT`, `product_catalogue`,
  `_layer`; `python/model/src/fundament_model/catalogue/` holds no `hardware/`
  directory and no `cpus.yml`.
