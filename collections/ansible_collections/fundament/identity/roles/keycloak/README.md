# keycloak

The IdP: PostgreSQL, the digest-pinned engine, its unit, the lockout-safe permanent admin, a once-only skeleton import, then the realm's policy, groups, derived clients, federation and browser flow converged.

## Inputs

The idp service's params, the federation and the derived clients; all bound. Options: `meta/argument_specs.yml`.

## Traps

Never re-import over a live realm. The browser flow binding runs last: it can lock everyone out, so it warns about missing passkeys and binds anyway, and a rollback is never blocked. A mapper or config update goes by REST: the module's update of an import-made component is refused with 400. The engine masks the bind credential: a rotation sets `keycloak_federation_force_bind_push`. A passkey is bound to its RP id for life, so the id is declared. The federation's filter on locked directory entries is compared and pushed with the other plain keys; an engine that refuses the write fails the converge.
