# fundament.edge

What faces users over HTTP: the reverse proxy, the central ACME issuer and its consumers, a static
site portal. Every input comes from `services.yml`: publications, TLS, the `acme` provider. Public
DNS records are `fundament.cloud`'s; the mechanism and what a site provides: `doc/edge.md`.

| Role | What it does |
|---|---|
| `nginx_reverse_proxy` | The TLS front of a `reverse-proxy` service |
| `acme_issuer` | The one ACME client, on the `acme-issuer` service's host |
| `acme_run_timer` | The daily timer on the node that carries the issuer's container |
| `acme_cert` | The consumer of a `share` delivery: mount check, path watcher, reload |
| `cert_receive` | The receiver of a `push` or `site-ca` delivery, where the type's server reads it |
| `docs_portal` | A `static-site` service: nginx, the promote program, the OIDC gate |
| `zulip` | A `zulip` service: the chat server on its encrypted volume, its dump and load programs |

| Playbook | What it does |
|---|---|
| `publish_docs` (`host`, `docs_publish_site`, `docs_publish_tree`, `docs_publish_revision`) | Ships a built tree to a portal and promotes it |
