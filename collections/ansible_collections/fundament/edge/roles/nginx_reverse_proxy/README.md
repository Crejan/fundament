# nginx_reverse_proxy

The TLS front: a sentinel default server (subpath publications, landing page or a single-purpose
302), one server per published name, rate zones, WebSocket map, an optional plain-HTTP redirect.

Inputs: bound from `services.yml` publications (`edge.publications`), the proxy's redirects and
its certificate delivery. `nginx_reverse_proxy_index_logout_url` per host, else the site's one captive portal's logout return (level `derived`); rate classes by class.

Traps: the default server is `server_name _`, never a real name, or nginx keeps the first block of
two and silently breaks the second. `merge_slashes` stays on: a 404 guard depends on it.
`X-Forwarded-*` are replaced, never appended. The chain file is served, not the leaf. Port 80 is
removed, not left listening, where no flow admits it. A missing certificate stops nginx: the
certificate and its SANs come first. Publishing adds no authentication: `auth: none` means the
upstream authenticates; `network` is the allow list here, `oidc` is the upstream's gate, `basic`
is refused by the binding. The landing page is `no-store`: a stale captive-portal 302 otherwise
sticks in the browser. A publication on its own port (`listen_port`) is served there on its
`listen_ip` alone; its landing link and its aliases' redirect carry the port.
