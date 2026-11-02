# opnsense_captive_portal

The captive portal's login page for each guest segment with a `portal` in the model, uploaded with
`save_template`. Runs in `playbooks/opnsense_portal.yml`.

Inputs: bound `opnsense_captive_portal_portals` (template name -> title, zone id, landing page,
portal origin, IdP issuer, client id), URL and API pair; per host delegate and certificate check.

Traps: a template name allows letters, digits, `.`, `,`, `_`, whitespace; no `-`. Link a template
to its zone once by hand (Services, Captive Portal, Zone). It takes effect at the next service
start, which disconnects every session: do that off-hours. Logout has two phases, the IdP's SSO
session first while the network is up, the stock `access/logoff/<zone>` last, with no navigation
after it. No `id_token_hint` is available, so the IdP shows a confirmation page.
