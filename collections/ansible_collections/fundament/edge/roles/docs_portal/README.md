# docs_portal

One built static site behind the reverse proxy: nginx over plain HTTP on the service's endpoint,
a strict header set and CSP, the promote program `fundament-docs-promote` as the only writer of
releases, and, where the publication says `auth: oidc`, an oauth2-proxy gate on loopback.

Inputs: bound from the `static-site` service (`sites`, its publication, its endpoint), the IdP's
issuer, and the slots `service/<service>/oidc-client-secret` and `cookie-secret`. With an
external issuer whose token carries no groups (`groups_api: google`), the gate uses
oauth2-proxy's google provider, the admin's mail and `site/provider/<issuer>/service-account`. Publish:
playbook `fundament.edge.publish_docs`.

Traps: a rebuilt portal serves 404 until the next publish (no release is in a backup). The gate
needs outbound HTTPS at converge; without it every request answers 500. 401 redirects to sign-in,
403 is shown as it is, or it loops. The gate requires an email claim, and the scope list stays
written out. `auth_request` copies one `Set-Cookie`, so the session stays minimal. A location that
sets a header drops the server's set. `open_file_cache` stays off: promote swaps a symlink. The
endpoint admits the proxy's segment and nothing wider.
The google provider needs domain-wide delegation of the group read scope to the service
account, and a group named by its mail address. One canonical origin: an alias is a 301.
