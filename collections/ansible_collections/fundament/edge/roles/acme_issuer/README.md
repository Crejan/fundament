# acme_issuer

The site's one ACME client (acme.sh, a pinned tag) in an ephemeral container: issues with DNS-01,
writes `server.key`, `server.crt`, `fullchain.pem` under `<store>/<primary>/`, and leaves
`acme-run.service`, which sweeps renewals and powers the container off. `acme_run_timer` starts it.

Inputs: bound from the `acme` provider, the `acme-issuer` service and `edge.certificates`. The
hook's environment is the record slot `service/<issuer>/dns-env`, variable name to value.

Traps: a public host never holds this credential. The client renews by age only, so a changed SAN
set forces a reissue. Exit 2 is success. The install registers on every run. EC keys only: the
client's `_ecc` directory and `--ecc` are fixed. DNS-01 only; wildcards and the `push` delivery are
not built.
