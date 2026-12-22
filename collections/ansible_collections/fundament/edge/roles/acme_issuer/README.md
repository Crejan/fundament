# acme_issuer

The site's one ACME client (acme.sh, a pinned commit) on one managed Linux host: issues with DNS-01,
writes `server.key`, `server.crt`, `fullchain.pem` under `<store>/<primary>/`, pushes each `push`
certificate to its consumer's `cert-push` account (`acme_issuer_push`, key
`acme_issuer_push_key_ref`), and leaves `acme-run.service`, which sweeps renewals. Two ways it
runs: in a container of a Proxmox node, `acme_run_timer` on the node starts it and the service
powers the container off; on any other host (a guest of an Incus host, a VM) it is
`acme_issuer_standalone`, stays up and has `acme-run.timer` of its own.

A consumer that is planned or parked is left out: its certificate is neither issued nor pushed,
and the run names it. A consumer that does not answer or refuses fails the run at its end, after
the others were served and the units were written.

Inputs: `acme_issuer_register_account_and_agree_to_terms`, required, no default: the site's agreement
to the CA's terms and the account the client registers there on its first issue; anything but true
stops the role at its first task, and the model refuses a host whose site left it out before
anything runs. Bound from the `acme` provider, the `acme-issuer` service and `edge.certificates`; the
schedule of a standalone issuer is a default. The hook's environment is the record slot
`service/<issuer>/dns-env`, variable name to value.

Traps: a public host never holds this credential. A consumer beside a standalone issuer on its
Incus host is pushed to like any other: `share` is a directory of a Proxmox node's dataset. The
client renews by age only, so a changed SAN set forces a reissue. Exit 2 is success. The install
registers on every run. A raised version is installed over the old client: raise `acme_issuer_client_commit` with
`acme_issuer_client_version`. An issuer that holds an account keeps it: no value is sent again.
`acme_issuer_renew_days` is the client's `--days`, days after the issue and not before the
expiry: keep it well below the lifetime of the CA's certificates, or the renewal comes on the
last day. A changed `dns_hook` or `acme_issuer_renew_days` reaches an issued certificate only
when `--issue` is next due: until then the sweep renews with the saved one. A tag from 3.1.8
on refuses a new `ec-256` key without `--force`. EC keys only: the client's `_ecc` directory
and `--ecc` are fixed. DNS-01 only; wildcards are not built. A renewal by the sweep is pushed
at the next converge.
