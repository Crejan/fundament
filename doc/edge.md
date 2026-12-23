# fundament.edge

*Explanation.*

What faces users over HTTP: the TLS front, the central ACME issuer and its consumers, a static
site portal. The model side (publications, TLS modes, deliveries, providers, public records) is
[model/edge.md](model/edge.md). Public DNS records are `fundament.cloud`'s. Rows, phases and `after`
reasons live in `python/model/src/fundament_model/catalogue/profiles.yml`; options of each role in
`meta/argument_specs.yml`, `ansible-doc -t role`; bound options in `meta/fundament.yml`.

| Role | Row | Runs where |
|---|---|---|
| `acme_run_timer` | `base`, predicate `acme_issuer_node`, `service`, Debian | The Proxmox node carrying the issuer's container; no other host |
| `acme_issuer` | `base`, predicate `acme_issuer`, `service` | The provider of the `acme-issuer` service |
| `acme_cert` | `base`, predicate `acme_share_consumer`, `service` | A host whose certificate arrives by `share` |
| `nginx_reverse_proxy` | `base`, predicate `reverse_proxy`, `service`, after `acme_cert` | The provider of a `reverse-proxy` service |
| `docs_portal` | `base`, predicate `static_site`, `service` | The provider of a `static-site` service with a site of its own |
| `zulip` | `base`, predicate `zulip_provider`, `service`, after `backup` | The provider of a `zulip` service |
| `cert_receive` | `base`, predicate `cert_receiver`, `service`, after `host_kit`, `zulip`, `nginx_reverse_proxy`, `meshcentral` | A host whose certificate arrives by `push` or `site-ca`, where its type says where it is read |

The rows follow the service rows: a host gets no edge class, only a service. Their host needs
`managed` for its `base` profile, and an apt family: another family is refused by name.

The proxy engine is the proxy host's role; the publication stays the model's. A publication's
`via` names a service of any type flagged `proxy: true` ([model/edge.md](model/edge.md#publications)):
the product's `reverse-proxy`, which `nginx_reverse_proxy` answers, or a site's own proxy type,
whose site role reads the same publications through the `site_publications` binding
([model/site-roles.md](model/site-roles.md#values-from-the-model)). Every consumer of a
publication (the portal's binding, the names, the public record) is the same behind either; the
certificate is issued where the front says `tls: acme`. A site proxy that does its own ACME says
no `tls` and the product issues nothing for it. The `acme` provider's `wildcard` field and a
wildcard certificate by DNS-01 stay unbuilt: the issuer issues per name.

| Playbook | Variables | What it does |
|---|---|---|
| `publish_docs` | `host`, `docs_publish_site`, `docs_publish_tree`, `docs_publish_revision` (optional) | Packs a built tree on the controller, unpacks it into `<root>/incoming`, calls the promote program |

[`fundament play`](converge/index.md#fundament-play) runs it as `edge.publish_docs`. Order on a new site: IdP client and secrets, issuer, proxy (certificate, names),
portal host, public record, first publish.

## nginx_reverse_proxy

Inputs bound by `bind_nginx_reverse_proxy` from `edge.publications` and the proxy's `redirects`:

- A publication without `path`: one server per name, then a hidden `301` server per alias. Locations
  in order: the type's root redirect (`= /`), the `{path, return}` rows, the type's rate-limited
  paths, the root with the publication's `rate_limit`. A publication with `path`: a subpath on the
  default server (`location = /p` 302, `location /p/` proxied).
- A publication at a `path` under the proxy host's own name (a name the serving host already
  holds at the address the publication is served at: its plain or zoned name) is admitted at
  load: the proxy serves its own name, and the publication is a subpath on the default server
  as any other. Without a `path`, or as an alias, the name is the host's and the load refuses
  the duplicate: nothing else takes a host's name whole.
- A redirect: a hidden `301` server, its name on the certificate.
- `auth`: `none` adds nothing; `network` renders `allow` per prefix of its segments and foreign rows
  (`edge.network_allow`, v4 and v6; the same list `site_publications` hands a site's proxy as
  `auth_allow`) and `deny all` in every location; `oidc` is the upstream's gate (a type flagged
  `oidc_gate`; refused at load otherwise); `basic` is refused by the binding, since no renderer exists.
- `listen`: the server binds the proxy's address on that segment. `port`: the server listens on
  that port instead of 443 (`listen_port`), its aliases' redirect and its landing link carry
  it ([model/edge.md#a-publication-on-its-own-port](model/edge.md#a-publication-on-its-own-port)).
  `default`: the root and every unmatched Host answer 302 to the canonical name instead of the
  landing page.
- Port 80 listens where a flow admits it on the proxy's host, and the redirect file is removed
  otherwise. Certificate directory and key name follow the delivery: `/etc/ssl/acme`, `server.key`
  for `share`; `/etc/nginx/ssl`, `key.pem` for `push` and `tls: internal-ca`, where `cert_receive`
  writes them (the `reverse-proxy` type's `certificate` block). Any other: a refusal.
- More than one provider behind one publication is refused: the proxy renders one upstream.

Traps:

- The default server is `server_name _`, never a real name: nginx keeps the first of two blocks with
  one name and silently breaks the second.
- `merge_slashes on` stays: a `/admin` 404 depends on it, and off, `//admin` reaches the console.
- `X-Forwarded-*` are replaced, never appended: a client's chain would poison rate limiting and
  brute-force detection upstream.
- `fullchain.pem`, never the leaf: strict clients fail without the intermediate.
- Rate limiting is volumetric, 429 and not nginx's 503, which reads as origin down.
- The landing page is `no-store`; a stale captive-portal 302 otherwise sticks in the browser.
- A new name needs its SAN first: the issuer runs before the proxy's reload. The issuer's daily
  sweep does not add a SAN; only its converge does.
- `ssl_stapling` is the source's; a CA without OCSP responders leaves it a logged no-op.
- An alias is a 301, never a second origin: that doubles the IdP client's URIs and splits the
  session cookie.
- Publishing adds no authentication. An unauthenticated read-only API is not read-only: do not
  publish a service that authenticates nothing with `auth: none`, even if its type allows it.

## acme_issuer, acme_run_timer, acme_cert

One issuer holds the DNS credential, on one managed Linux host, run in one of two ways. In a
container of a Proxmox node, `acme_run_timer` on the node starts the container daily (02:30 plus up
to an hour, persistent), waits up to 60 s for systemd and triggers `acme-run.service`, which sweeps
renewals with `acme.sh --cron` and powers the container off. On any other host (a guest of an Incus
host, a VM, a machine) the issuer is `standalone`: it stays up, `acme_issuer` installs an
`acme-run.timer` of its own on the same schedule (`acme_issuer_on_calendar`), and the service does
not power it off. The binding derives which: a container whose parent lists
`fundament.virt.lxc_container` is run by its node, anything else is standalone. A converge of the
issuer issues what is missing, forces a reissue when the SAN set differs from the existing certificate's, and
registers the install step for each.

Files: `<store>/<primary>/{server.key,server.crt,fullchain.pem}`, key `0640`; on a standalone
issuer the store is a plain directory of its own disk, mounted nowhere. A share consumer's
container mounts only its own directory read-only at `/etc/ssl/acme` (`edge.CERT_MOUNT`,
`guests.guest_mounts`, `subdir`); its source directory is created on the node before the container
starts. `acme_cert` fails when the certificate is missing and installs a path unit that runs
`reload-or-restart` on the certificate's units.

Traps:

- A public host never holds the credential. It writes the whole zone.
- The client renews by age only; only the SAN comparison reissues on a changed list.
- `acme_issuer_renew_days` is the client's `--days`: it counts from the issue, not back from the
  expiry (30: due on day 29 of a certificate's life). Keep it well below the lifetime of the CA's
  certificates. At or above that lifetime the client renews one day before the end, and one
  failed run lets the certificate lapse. A negative value counts back from the expiry. A CA that
  states a renewal window (ARI) can bring the renewal forward.
- Exit code 2 is "still fresh"; `changed` is read from the output.
- The install step runs every converge: it is what refreshes the share.
- First converge: the issuer before its consumers, or `acme_cert` stops the consumer, naming both
  causes. An empty mount directory is a legitimate state until then.
- A container its node starts is off most of the day: `presence: ephemeral` on its host, and its
  firewall set applied at create, or stale rules lock the controller out of the run that would fix
  them. A standalone issuer is up: it states no `presence`, so monitoring alerts when it is down.
- A rebuild reissues, it does not restore; a rebuild loop runs into the CA's duplicate limit.
- acme.sh `3.1.7` is pinned by its commit (`acme_issuer_client_commit`) and was not verified against a CA in the sandbox.

A converge of the issuer also pushes each `push` certificate whose consumer has a receiver
([cert_receive](#cert_receive)): the consumer's ed25519 host key pinned by a keyscan from the issuer,
then `ssh` to `cert-push@<consumer>` with `{key, fullchain}` on stdin and no command; a refusal fails
the run with the receiver's reason. A renewal reaches its consumer at the issuer's next converge, not
at the daily sweep. A consumer that does not answer the keyscan, or refuses, keeps no other from its
certificate: the push is the role's last step, serves every consumer that answered and then fails the
run naming each that did not take its certificate, the renewal unit and timer already in place.

A consumer that is `planned` or `parked` is left out (`acme_issuer_left_out`): its certificate is
neither issued nor pushed, whatever its delivery, and the run names it. The first converge of the
issuer after its host file loses the word issues and pushes it. A certificate issued before its host
was parked stays registered with the client, and the daily sweep goes on renewing it in the store.

Not built: the `wildcard` field of the provider, `http-01`
(refused by the binding).

## docs_portal

nginx serves `<root>/current/<site>` over plain HTTP on the service's `http` endpoint, with HSTS,
`nosniff`, `X-Frame-Options`, `Referrer-Policy`, `no-cache` and a same-origin CSP. With a publication
`auth: oidc`, an oauth2-proxy on loopback answers `auth_request`; the binary is pinned by version and
checksum and fetched at converge. `fundament-docs-promote` is the only writer of `releases/`,
`current/` and `manifest.json`: it validates the staged tree (`index.html`, no symlink, no special
file, no root dotfile, the extension allowlist, the three caps), keys the release on a content
fingerprint, swaps by renaming a temporary symlink, and prunes excluding the current release by
resolved path. An unchanged tree is a no-op that burns no retention slot.

The binding takes the one site of the service without a `target`; two are refused, since a built
`site_url` assumes the root. A site with a `target` is the `web-hosting` driver's, not this role's.
The gate's client id is the service's name (under an external issuer the stored
`service/<service>/oidc-client-id`), its redirect URI `https://<name>/oauth2/callback`
([model/idp.md](model/idp.md#derived-clients)). With an external issuer whose token carries no
groups (`groups_api: google`), the gate runs oauth2-proxy's `google` provider: `google_groups` are
the publication's groups as `<group>@<group_domain>`, looked up as `admin_email` with the service
account key from `site/provider/<issuer>/service-account`
([model/idp.md#an-external-issuer](model/idp.md#an-external-issuer)).

Traps:

- A rebuilt portal serves 404 until the next publish: no release is in a backup. Publish is the last
  step of every rebuild.
- The gate needs outbound HTTPS at converge. Without it nginx still starts and every request answers
  500 from the subrequest.
- 401 redirects to sign-in, 403 shows as it is; redirecting a 403 loops on `/oauth2/start`.
- The gate requires an email claim: a user without a mail attribute cannot log in.
- `scope` is written out: the gate adds `groups` implicitly and the IdP rejects a scope the client
  does not carry. The claim comes from the client's mapper.
- `auth_request` copies one `Set-Cookie`: `session_cookie_minimal`.
- The `google` provider needs the service account's domain-wide delegation of the group read
  scope and outbound HTTPS to the vendor's directory API; a group is its mail address.
- The gate's scheme and host are pinned to the canonical name; the listener is plain HTTP.
- `absolute_redirect off`, or nginx absolutises a redirect with its own port. `open_file_cache off`:
  promote swaps a symlink under the root.
- A location that sets a header drops the server's set; `error_page` in a location replaces the
  inherited one.
- The CSP is the control against injected script: no CDN host ever. Vendor a diagram library.
- The endpoint admits the proxy's segment and nothing wider: it has no TLS and no perimeter.

## zulip

The provider of a `zulip` service, a type with its own nginx on 443 (`trusts_proxy: false`), an `sso`
client (callback `/complete/oidc/`), a `restore` block and a `chat` delivery. In order: the host's one
LUKS2 volume found and opened ([linux.md#luks_volume](linux.md#luks_volume)) and Postgres bound onto it;
the pinned installer on the first run only, with a self-signed certificate (certbot would prompt for
the terms and die on EOF); the uploads bound onto the volume, migrated once; `fundament-zulip-dump`,
`-guard`, `-load` under `/usr/local/sbin` for `fundament.storage.backup`, which a backup entry with
`source: {service: <chat>}` drives (the dump is a tree of files, not Zulip's tar.gz:
[storage.md#backup](storage.md#backup)); then the restore point of the service's backup entries; the settings the
model holds (push, mail relay); the OIDC block, so the current issuer wins over a restored
`/etc/zulip`; the organisation and the bots; last, where the site states it, the registration at
the vendor's push service.

The organisation and the bots: on a server without an organisation, the first one is made at the
root of the server's name by `manage.py create_realm`, with its owner and no password. Each
[bot slot this server writes](model/secrets.md#a-slot-a-converge-writes) that holds no value gets
its bot (`alerts-<receiver>`, `booking-<estate>`), owned by the organisation's first owner, and
the bot's zuliprc goes into the slot; an existing bot of that name gives its key and no second one
is made. No documented command makes a bot: `files/zulip_accounts.py` runs in `manage.py shell`
and calls into Zulip's code, so it is checked again at each bump of `zulip_version`. Each run
also checks the stored key of every filled bot slot against the server's. A check run
only says what it would make. Not run on a real Zulip.

Bound by `bind_zulip`: the name (the first `via: self` publication, else the host's), the volume's
size, mount, name, slot `host/<host>/luks-<volume>` and `device` where stated, and the issuer, client
id (the service name; under an external issuer the stored `service/<service>/oidc-client-id`) and
secret `service/<service>/oidc-client-secret` where the site has an IdP or an external issuer; without one Zulip keeps its own login. A host with no volume or more than one is
refused. Bound as well: `zulip_bots`, the slots this server writes. Also bound: the site's one mail relay
(`zulip_email_*`, `zulip_noreply_domain`; without one Zulip sends no mail) and the backup entries
the restore point reprovisions (`zulip_restore_*`). Site values: `zulip_admin_email`,
`zulip_organization_name`, `zulip_organization_owner` (`{email, full_name}`, the address the
sign-in at the issuer states), `zulip_version` (in lockstep with the live server: a restore installs
it), `zulip_installer_sha256` (the tarball's digest; empty takes the one the role pins for its default
version, any other version leaves the tarball unchecked: the download warns and `fundament check` lists a finding; a malformed digest stops the run before its first change, and a digest the file does not match stops the download),
`zulip_oidc_display_name`, `zulip_enable_push_and_agree_to_terms` (required, true or false) and
`zulip_usage_statistics` (default false).

The vendor's push service: the role never accepts the vendor's terms and never registers the server
there unless the site states it, and has no default either way: `zulip_enable_push_and_agree_to_terms`
is required, and a host that does not state it is refused before the run changes anything, with a
line that names the value and links the terms. `true` accepts the vendor's Terms of
Service (<https://zulip.com/policies/terms>) for its Mobile Push Notification Service in the name of
`zulip_admin_email`, registers the server with its public name and that address, sends the basic
metadata of each organisation every hour, needs a paid plan above ten users, and has every
organisation require end-to-end encrypted notifications; `false` installs without push and accepts
nothing. `zulip_usage_statistics: true` (refused unless the first is true) adds the usage statistics. The two settings are held on every converge; a registration
made earlier is never deactivated by the role (the hand step is in the
[role's README](../collections/ansible_collections/fundament/edge/roles/zulip/README.md#switching-push-off)).
Record: [the ADR](adr/a-chat-server-registers-at-the-vendors-push-service-only-where-the-site-states-it.md).

The trusted certificate replaces the installer's pair through `cert_receive`: the `zulip` type's
`certificate` block names `/etc/ssl/private/zulip.key`, `/etc/ssl/certs/zulip.combined-chain.crt` and
reloads `nginx.service`.

Not built: in-place upgrades; a password for the owner of an organisation on a server without a
sign-in ([operate/first-install.md](operate/first-install.md#the-chat-servers-bots)).

## cert_receive

A delivered certificate where the host's servers read it, from the `certificate` blocks of the types
it provides. Both modes install through the kit program `fundament-cert-receive`
(`/etc/fundament/cert-receive.json`: names, places, reload units): it checks the pair with `openssl`
(the key is the leaf's, the leaf valid now and naming every name), writes each file that differs
(key `0600`) and reloads the units, printing `installed` or `unchanged`.

- `push`: the account `cert-push` with the issuer's key line in `/etc/ssh/admin_keys/cert-push`,
  `restrict`, its expiry and `from=` the issuer's addresses, forced to `/usr/bin/sudo -n
  fundament-cert-receive`; the grant `cert-install` (`!authenticate`) is rendered by
  `local_accounts` or `ldap_client`, and on a directory site always by `admin_keys` (a command
  account is no directory user). Until the first push, a place with no pair gets a self-signed stand-in valid a day,
  so a server that needs one (nginx) starts; the push replaces it. The issuer sends the pair
  ([above](#acme_issuer-acme_run_timer-acme_cert)).
- `site-ca`: a P-256 key kept at `/etc/fundament/cert/site-ca.key`, its request signed by
  `fundament.core.site_ca_sign` with the current certificate, renewed `cert_receive_renew_days`
  (30) before expiry, valid `cert_receive_days` (365); the pair goes through the same program.

Which types take a received certificate (`certificate` block):

| Type | Server | Places |
|---|---|---|
| `reverse-proxy` | nginx (`nginx_reverse_proxy`), also every `tls_front` type behind it, such as `idp` | `/etc/nginx/ssl/{key.pem,fullchain.pem}` |
| `zulip` | Zulip's nginx | the installer's pair |
| `remote-console` | MeshCentral | its `webserver-cert-*` files |

Not: `identity` (IPA's web certificate goes through its own install program and a path unit over
the share mount: only a `share` delivery reaches it), `firewall-gui`
(the appliance, no Linux receiver), `http-app` (the site's own role reads the delivery; its type
names no server), `dcv` (a seat publishes no name, so it has no certificate; DCV keeps its own
pair). The plain-HTTP types (`idp`, `static-site`, `dashboards`, ...) terminate no TLS: published
`via` a proxy, the proxy's certificate covers them; a `via: self` publication with `tls: acme` on
one derives a certificate no server reads.

Traps:

- A refused pair leaves the one in place; the issuer's or this run fails with the reason.
- The account needs admin_keys' sshd path; the role refuses otherwise.
- The issuer's caller key is the slot `account/cert-push/ssh-key`, its public half
  `public/account/cert-push/ssh-key.pub`: `fundament secret init` makes both. Without the
  public half a push consumer's `cert_receive_key` is refused, and `fundament check` lists it.
- The `cert-install` grant lands wherever the account is: through `local_accounts` or
  `ldap_client`, or, on a directory site, `admin_keys` (`people.unrendered_grants`).

## What a site provides

| Input | Set in | What it is |
|---|---|---|
| `reverse-proxy` service: `provided_by`, `segments`, `tls: acme`, `exposure` | `services.yml` | The proxy host, on the segments it reaches upstreams and clients on |
| or a site type with `proxy: true` and its site role | `catalogue/service-types.yml`, `collections/` | A proxy of the site's own engine; its publications through `site_publications` |
| `redirects` (map, default empty) | proxy service `params` | Retired name to the name it redirects to, both relative to the base domain |
| `publish` on each service: `names`, `via`, `auth`; `aliases`, `path`, `endpoint`, `upstream_tls` (`plain` acknowledges a clear hop off a backend segment), `rate_limit`, `locations`, `listen`, `hidden`, `default`, `port` | `services.yml` | What the proxy renders, certifies and names |
| A flow admitting 80 on the proxy | `policy.yml` | `nginx_reverse_proxy_http_redirect` derives from it (bound); none, no listener on 80 |
| `nginx_reverse_proxy_index_logout_url` (str) | host `params` | The landing page's logout link; the logout return of the site's one captive portal (`segments.yml` `portal` `sso`) where no level states it, empty without one |
| `nginx_reverse_proxy_rate_limits` (dict, default general 30r/s, auth 5r/s) | class | Rate classes; the model's `general` and `auth` must stay keys |
| An IdP service with a public publication `via` a proxy | `services.yml` | The landing page's account link (bound); the gate's issuer. The `idp` type is `tls_front`: `via: self` and a public flow to its ports are refused; a `reverse-proxy` service on the IdP host fronts it |
| `acme` provider: `directory`, `dns`, `dns_hook`, `register_account_and_agree_to_terms` (true; not stated is a finding on the issuer's host that the pre-flight refuses, false is refused at load); `contact`, `key_type`, `challenge` (`dns-01`, the default), `wildcard` (not built, see above) | `site.yml` `providers` | The CA's ACME URL, the `public-dns` provider, acme.sh's hook name (`dns_nsupdate`, ...; per `public-dns` driver below; `dns_hetzner` is refused), the account's role address (else `site.yml` `contact`), `ec-256` or `ec-384` |
| `acme-issuer` service: `provided_by`; `store` (str, default `/srv/certificates`) | `services.yml` | A managed Linux host: a container of a Proxmox node (started by its node) or any other host (standalone); where it keeps certificates |
| A dataset mounted on the issuer at `store` | `storage.yml` | The share a `share` consumer's directory is mounted from; refused at load where a certificate is delivered by `share` and none is mounted |
| `presence: ephemeral`, `classes: [managed]` on the issuer's host | `hosts/<name>.yml` | Not expected up between runs; the row needs the class |
| `service/<issuer>/dns-env` (record, gate stop) | secret store | The hook's environment, variable name to value: `fundament secret put service/<issuer>/dns-env --from-file F --kind record`. For a zone at `ionos`: `dns_ionos` reads `IONOS_PREFIX` and `IONOS_SECRET`, the two halves of the API key `<prefix>.<secret>`; at `hetzner`: `dns_hetznercloud` reads `HETZNER_TOKEN`, the project's Cloud API token, the value of `site/provider/<provider>/token` |
| `acme_issuer_renew_days` (int, default 30), `acme_issuer_client_version` (str, default `3.1.7`), `acme_issuer_client_commit` (str, the commit that tag names) | class | The client's `--days`, days after the issue, below the CA's certificate lifetime; the client's release number and the commit it is cloned at, raised together |
| `acme_run_timer_on_calendar`, `acme_run_timer_randomized_delay` | class | The daily schedule, default 02:30 plus an hour |
| `static-site` service: `provided_by`, `segments`, `endpoints.http` (default 8080), `sites` (one name without `target`, `keep_releases` default 3), `publish` | `services.yml` | The portal, on a backend segment; the site name is the publish entry's |
| `sites.<name>` with `target` and `source` | `services.yml` | A site the `web_deploy` play mirrors onto a `web-hosting` provider ([cloud.md](cloud.md#web_deploy)); never this role's |
| `auth: {oidc: {groups: [...]}}` on the publication | `services.yml` | Identity groups the gate admits; none of it, no gate |
| `auth: {network: {segments: [...], foreign: [...]}}` on the publication | `services.yml` | The sources the proxy allows, as segments of the site and foreign rows of `policy.yml` (a mesh's prefixes), at least one of them |
| `service/<service>/oidc-client-secret`, `service/<service>/cookie-secret` (generated) | secret store | The gate's two secrets; `fundament secret init` fills them, the IdP reads the first by pointer |
| with an external issuer: `service/<service>/oidc-client-id` and `oidc-client-secret` (imported) | secret store | The client registered there ([model/idp.md](model/idp.md#an-external-issuer)) |
| `docs_portal_cookie_name` (str, default `_fundament_docs`), `docs_portal_cookie_expire` (str, default 8h), `docs_portal_oauth2_version`, `_sha256` | class | Session cookie and gate binary |
