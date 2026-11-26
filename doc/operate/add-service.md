# Add a service to a host

*Task.*

Bind a service type the catalogue has to a host or a class, so its role runs there and the model
derives its flows, slots and tier. A type the catalogue lacks is a question to the operator
([build-site.md](build-site.md)).

## Files

- `services.yml`: one entry, `name -> {type, provided_by, segments?, endpoints?, exposure?, tls?,
  monitoring?, params?, forwards?}`. `provided_by` is `{host: <name>}` or `{class: <name>}` (every
  host of the class, at least one). `params` binds the type's typed parameters; a required one
  without a default must be set. Fields:
  [../../model/README.md#servicesyml](../../model/README.md#servicesyml). A second listener of
  one service (the IdP's admin console, for one) is a second `publish` row with `listen`, bound to
  the proxy's address on a segment, not a second service
  ([../identity.md#what-a-site-provides](../identity.md#what-a-site-provides)).
- The type: its `description`, `endpoints`, `params`, `secrets` and blocks are its row in the
  product's `service-types.yml` (`python/model/src/fundament_model/catalogue/`, in an installed
  release under `fundament_model/catalogue/` of the tool's environment) or the site's
  `catalogue/service-types.yml`.
- `hosts/<host>.yml` `classes`, only where the type's role runs under a profile the host's
  classes do not name yet. Each collection page's role table names the profile and predicate of
  every role (for example [../identity.md](../identity.md)): a row in `base` with a provider
  predicate (`ca_provider`, `pxe_provider`) runs on any managed host that provides the type; a
  row in another profile needs the class that names it.
- `policy.yml`: only for a flow the model does not derive. A client of the service reaches it by
  a declared flow to `{service: <name>}` ([open-flow.md](open-flow.md)).

## Commands

| Command | Expect |
|---|---|
| `fundament check SITE` | loads; a required param no level sets is a finding naming the host, role and option ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs)); the lock finding when derived flows change |
| `fundament flows --site SITE` | the derived flows of the type (scrape, proxy, dns, share and the others, [../model/policy.md#derived-flows](../model/policy.md#derived-flows)) as `+` lines; review, `--apply` |
| `fundament secret SITE slots` | the type's slots, under `service/<name>/...` or the entity the type keys them by |
| `fundament doc SITE` | `services.md` (endpoints, publications, auth) and the host's page with the new role in converge order |

## Who does what

- **Agent:** the entry, the checks, the commit with the lock; the operator's list of `gate=stop`
  slots to import with the source of each value.
- **Operator:** the imports, then `fundament converge SITE --limit <host> --check` and the real
  run. A service can move the host to another tier ([../model/roles.md#tiers](../model/roles.md#tiers)):
  the summary shows it. A flow to or from the appliance takes effect only with
  `fundament play SITE network.opnsense_converge -e fundament_firewall=<appliance>`
  ([open-flow.md](open-flow.md)).

## Concept page

[../model/services.md#types-and-bindings](../model/services.md#types-and-bindings); typed
parameters: [../model/catalogue.md#typed-parameters](../model/catalogue.md#typed-parameters);
the active rule: [../model/catalogue.md#blocks-and-the-active-rule](../model/catalogue.md#blocks-and-the-active-rule).

## Not needed

Bindings and the profile table's ordering; the collection page beyond its role table and its
"What a site provides".
