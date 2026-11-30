# Move the release pin

*Task.*

`site.yml` `release` names the product release the site is written against: the major.minor of
`fundament --version`, quoted (`release: "0.6"`). `converge` and `play` refuse another
major.minor with exit 2 before the store opens; `check` lists it as a `release:` line. Another
patch of the same major.minor passes. Nothing moves the pin for you, and no flag accepts an
older release ([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)).

## Files

- `site.yml` `release`, quoted.
- `policy.lock`, as the new release renders the rules.
- Whatever the new release reads differently: a renamed role in `catalogue/profiles.yml` and in
  host, hardware and CPU `params` is refused at load by its old name
  ([../model/roles.md#what-a-site-provides](../model/roles.md#what-a-site-provides)).

## Commands

In this order, with the new release installed on the controller
([../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli)):

| Command | Expect |
|---|---|
| `fundament --version` | the new release and the commit it was built from: `fundament <version> (built from <commit>)` |
| `fundament check SITE` | a `release:` line naming the pin and the installed version; every `model:` line is a change the site must adapt to; every new `finding:` line is something the new release refuses on a host ([read-findings.md](read-findings.md)) |
| `fundament flows --site SITE` | per host the rules the new release adds, removes or widens, and the appliance's; review each |
| `fundament flows --site SITE --apply` | `written: policy.lock` |
| edit `release` in `site.yml`, `fundament check SITE` | no `release:` line |
| `fundament secret SITE slots` | new `gate=stop` slots the new release derives |
| `fundament doc SITE` | `findings.md` and the host pages, to diff against the build from the old release |

Commit the pin, the lock and the adaptations together; the message names the product commit
`fundament --version` printed: `repinned to <commit>`. That line is where the site records the
commit it was read against, not its README
([site-pages.md#the-product-commit](site-pages.md#the-product-commit)). A new build of the same
major.minor moves no pin: where the site adapts to one all the same, its commit says
`repinned to <commit>` too.

## What a repin brings

What a release asks of a site beyond the table above, by the change that brought it.

### Every site has its own CA

From the release where every site has its own CA
([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md)), `site.yml` holds
no `site_ca` (the load refuses it as an unknown key: delete the line), and every site derives
the two slots `site/ca/x509` and `site/ca/ssh`. `fundament secret SITE slots` lists both; the
operator makes them once, on the controller in the site checkout (an agent never runs `init`):

| Command | Expect |
|---|---|
| `fundament secret SITE init site/ca/x509` | `public file: .../public/site/ca/x509.pub` and `created`; on a site that had the CA, `site/ca/x509: exists; init is create-only`, nothing to do but commit the half if it is not |
| `fundament secret SITE init site/ca/ssh` | the same for `public/site/ca/ssh.pub`, one `@cert-authority * <key>` line |
| `git -C <site checkout> add SITE/public/site/ca/x509.pub SITE/public/site/ca/ssh.pub`, then commit | `git status` clean |

Without the two `init`s the next converge's gate makes both slots and writes the halves, and the
run after it is refused until they are committed
([../converge/index.md#the-boundary](../converge/index.md#the-boundary)). `fundament check`
passes without them, but an appliance whose `opnsense_converge_areas` name `trust` (the default)
is refused its converge with the finding `host <box>: the trust area imports the site CA and
public/site/ca/x509.pub is missing; run the secret gate and commit the public half` until
`x509.pub` is committed; after that its run imports the site CA as an authority. A box that
keeps its own trust store and IPsec leaves `trust` and `ipsec` out of its areas.

At each host's next converge: `ssh_host_cert` on every converged host (an SSH host certificate
and an sshd drop-in, `sshd -t` checked), `host_tls` on the providers of `approval-broker` and
`player` (the host's TLS pair; the services take its key by systemd credential and no longer
read the hand-made files under `/etc/page/tls` and `/etc/player/tls`, which the operator
removes after hand check H10, [../model/approvals.md#hand-check-h10](../model/approvals.md#hand-check-h10)).
No converge is forced. The plain-NFS finding of a site without a directory now ends
`; xprtsec mtls closes it` on every site: acknowledged entries under the old text show as
`no such finding any more`, and the new lines are acknowledged again
([read-findings.md](read-findings.md)).

### A store goes by name and base domain

From the release where a store goes by its site's name and base domain
([../adr/store-goes-by-name-and-base-domain.md](../adr/store-goes-by-name-and-base-domain.md)),
every command that opens the store of a site set up before is refused with exit 4 until the
operator has moved it, once per site and controller. The site's files do not change. With no run,
`fundament ssh` or `fundament cp` of the site open on the controller:

| Command | Expect |
|---|---|
| `fundament secret SITE status` | exit 4 and `store <site>.<base domain>: ... lies under the bare name`, the old paths, and the commands, one per line; nothing is moved |
| the printed commands, in their order | no output; after each, `fundament secret SITE status` prints what is left |
| `fundament secret SITE status` | `usable` and the checkout's path |
| `fundament secret SITE check` | what it listed before the repin |

Which commands are printed depends on where the controller keeps the store; `SECRETS` is
`~/.config/fundament/secrets`, `KEY` is `<site>.<base domain>`, and the last command is the same in
every row: it appends `[site] repository` to `SECRETS/KEY.toml`, making the file where there is none.

| The controller has | Printed before the last command |
|---|---|
| `SECRETS/<site>`, no settings file | `mv SECRETS/<site> SECRETS/KEY` |
| `SECRETS/<site>` and `SECRETS/<site>.toml`, which names no `checkout` | `mv SECRETS/<site> SECRETS/KEY`, `mv SECRETS/<site>.toml SECRETS/KEY.toml` |
| `SECRETS/<site>.toml`, which names a `checkout` | `mv SECRETS/<site>.toml SECRETS/KEY.toml`; the checkout stays at the path the file names, `SECRETS/<site>` or a name of its own |
| `SECRETS/<site>.key` beside one of these | also `mv SECRETS/<site>.key SECRETS/KEY.key`; an exported key under another name is the operator's to rename, the product reads it nowhere |
| a store that is at its place already, with no repository recorded (a keychain, a second controller's clone) | nothing |

A path under the bare name may be another site's: that of a site of the same name in another
repository, or a checkout the settings file of another site names. The refusal cannot tell. Such a
path is not moved from here: run the other site's commands first, or here the last command alone.
The wrong `mv` is undone by the reverse `mv`; a checkout of a site of another name is refused
afterwards by its sentinel, one of the same name is not.

A site with no store yet has nothing to move: `init-store` makes it under the new name and records
the repository. An origin is a site of its own with its own store, and moves by its own commands. A
keychain store reads the service `fundament/<site>.<base domain>` from then on, and the items of
the old service are neither read nor moved. What names an old path outside the product (a backup's
or a dotfile sync's exclusion) is the operator's to adapt. The converge's settings
(`SECRETS/converge/<site>.toml`) and the run state (`~/.local/state/fundament/<site>`) keep the
bare name and do not move. A site whose origin is named like it is refused at load: one of the two
is renamed first ([../model/origin.md#the-origin](../model/origin.md#the-origin)).

## Who does what

- **Agent:** adapts the files to what the check and the lock show, runs the commands above, commits;
  the operator's list: the release to install, new `stop` slots, the converge.
- **Operator:** installs the release (`make install` in the product checkout at the release,
  [install-release.md](install-release.md#build-and-install)), imports, then
  `fundament converge SITE --check` and the real run.

What the product does not give: a changelog per release or a list of what changed between two
releases. The lock and the findings are the only machine view of a repin.

## Concept page

[../converge/index.md#the-release-pin](../converge/index.md#the-release-pin);
the lock: [../model/policy.md#policylock](../model/policy.md#policylock).
