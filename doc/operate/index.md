# Operating a site

*Explanation.*

The tasks of a site's administrator and of an agent working in a site repository: which files a
task edits, which command shows the result, who runs what, and the one concept page that explains
the nouns. Each task page has the same shape. The site's own facts (contacts, contracts, by-hand
steps) are the site's: [site-pages.md](site-pages.md).

## The change loop

Every change to a site runs the same loop. The agent (or an administrator acting as one) edits and
checks on a branch of the site repository; the operator takes the branch to `main`, fills the store
and converges.

```mermaid
sequenceDiagram
  participant A as Agent
  participant S as Site repository
  participant O as Operator
  participant H as Hosts
  A->>S: edit model files on a branch
  A->>A: fundament check
  A->>A: fundament flows, review the diff
  A->>A: fundament secret slots
  A->>S: commit (policy.lock with it)
  A->>O: the exact commands: imports, plays, converge
  O->>S: merge to main
  O->>O: fundament secret put / init (stop slots)
  O->>H: fundament converge --check
  O->>H: fundament converge
  O->>S: commit the public halves the report names
```

| Step | Who | Command | Expect |
|---|---|---|---|
| Edit | agent | the files the task page names | |
| Check | agent | `fundament check` | exit 0 `ok`; 1 with `finding:`, `role:`, `release:` or `layout:` lines; 2 `model:` lines on stderr, the site does not load ([read-findings.md](read-findings.md)) |
| Flows | agent | `fundament flows` | the lock against the model, `-`/`+` lines; exit 0 equal, 1 different, 2 no load. After review `fundament flows --apply` rewrites `policy.lock` and `policy.proposed.yml` ([../model/policy.md#policylock](../model/policy.md#policylock)) |
| Slots | agent | `fundament secret slots` | one line per slot: ref, `kind=`, `gate=`, `generator=`, `required=`, `public=`; reads no store. A new `gate=stop` slot is a value the operator must import |
| Commit | agent | `git commit` on the branch | the lock and any `policy.proposed.yml` in the same commit |
| Hand over | agent | a list of the operator's commands, written out | the agent runs none of them |
| Merge | operator | onto `main` of the site checkout | the converge refuses any other branch and any dirty file ([../converge/index.md#the-boundary](../converge/index.md#the-boundary)) |
| Store | operator | `fundament secret put <ref> --from-file F`, `init <ref>` | each `stop` slot filled; `put` into a pair slot prints the public file to commit |
| Converge | operator | `fundament converge --check`, then without `--check` | exit codes: [failed-converge.md](failed-converge.md) |
| Commit halves | operator | `git commit public/` | the report lists the public halves the gate wrote; the next run is refused until they are committed |

The agent never runs `fundament secret` other than `slots`, and never runs `converge`, `play`,
`part`, `person`, `controller`, `ssh`, `cp`, `adopt`, `discover`, `boot`, `iso`, `ca list` or
`ca revoke`: they open the store, reach hosts or write outside the site files ([../secret-store/index.md#the-agent-boundary](../secret-store/index.md#the-agent-boundary)).
It writes the operator each command complete: the directory, the command, what to expect.

## Tasks

| Task | Files | Task page | Concept page | Do not read |
|---|---|---|---|---|
| Add a host of an existing class | `hosts/<host>.yml`, `attachments/<segment>.yml`, `policy.lock` | [add-host.md](add-host.md) | [../model/hosts.md](../model/hosts.md) | the loader's stages, `doc/secret-store/providers.md` |
| Add a service to a host | `services.yml`, perhaps `hosts/<host>.yml` (a class) | [add-service.md](add-service.md) | [../model/services.md#types-and-bindings](../model/services.md#types-and-bindings) | the role surface in `roles.md` |
| Open a flow | `policy.yml`, `policy.lock` | [open-flow.md](open-flow.md) | [../model/policy.md](../model/policy.md) | Aerleon, NAT |
| Switch on a node's firewall | `hosts/<node>.yml` `params`, `policy.lock` | [switch-node-firewall.md](switch-node-firewall.md) | [../virt.md#proxmox_firewall](../virt.md#proxmox_firewall) | the nftables backend |
| Take a node to a venue | `hosts/<node>.yml` `roaming_uplink` | [take-node-to-venue.md](take-node-to-venue.md) | [../network.md#roaming_uplink](../network.md#roaming_uplink) | networkd's and iwd's own configuration |
| Add a person | `persons.yml`, perhaps `people.yml`, `identity.yml` | [add-person.md](add-person.md) | [../model/people.md](../model/people.md), [../model/groups.md](../model/groups.md) | the IdP internals in `idp.md` |
| Offboard a person | `persons.yml`, `people.yml` (`retired_uids`) | [offboard-person.md](offboard-person.md) | [../model/people.md#which-backend-a-site-has](../model/people.md#which-backend-a-site-has) | the IdP internals in `idp.md` |
| See what a person still holds | nothing; `leaver` on the site's own types | [offboard-person.md#what-a-person-still-holds](offboard-person.md#what-a-person-still-holds) | [../model/catalogue.md#the-leaver-block](../model/catalogue.md#the-leaver-block) | the holders' task files |
| Run a host without the directory client; give or take root there | `catalogue/classes.yml`, `hosts/<host>.yml`, `policy.yml` | [host-without-directory-client.md](host-without-directory-client.md) | [../model/people.md#a-host-without-the-directory-client](../model/people.md#a-host-without-the-directory-client) | the IdP internals in `idp.md` |
| Revoke a host's certificate | `public/site/ca/revoked.txt` (by the command), the broker's `client_release` | [revoke-host-certificate.md](revoke-host-certificate.md) | [../identity.md](../identity.md) | the roles that read the list |
| Rotate a secret | none in the site; `public/` for a pair | [rotate-secret.md](rotate-secret.md) | [../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates) | `providers.md` |
| Rotate a shared directory client | none in the site | [rotate-shared-ldap-client.md](rotate-shared-ldap-client.md) | [../model/people.md#a-shared-client](../model/people.md#a-shared-client) | |
| Change a site's base domain (operator; moves the store on each controller) | `site.yml` `base_domain` | [change-base-domain.md](change-base-domain.md) | [../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is) | |
| Move the release pin | `site.yml` (`release`, `release_sha256`, `release_source`), `policy.lock` | [repin.md](repin.md) | [../converge/index.md#the-release-pin](../converge/index.md#the-release-pin) | |
| Make a release (operator, on the Mac) | none in the site | [release.md#the-command](release.md#the-command) | [../converge/index.md#the-release-pin](../converge/index.md#the-release-pin) | |
| Read a finding | none | [read-findings.md](read-findings.md) | [../model/index.md#loading](../model/index.md#loading), step 8 | |
| See which hosts are in sync | none | [site-overview.md](site-overview.md) | [../converge/index.md#the-report](../converge/index.md#the-report) | |
| Accept a known vulnerability | `vulnerabilities.yml` | [accept-vulnerability.md](accept-vulnerability.md) | [../observability.md#vuln_scan](../observability.md#vuln_scan) | Alertmanager silences |
| A converge failed | depends on the cause | [failed-converge.md](failed-converge.md) | [../converge/index.md](../converge/index.md) | |
| Replace or reinstall a host | `hosts/<host>.yml`, `attachments/`, `names.yml` | [replace-host.md](replace-host.md) | [../enroll.md#the-chain](../enroll.md#the-chain) | |
| Set up a controller | none in the site | [new-controller.md](new-controller.md) | [../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings) | |
| End a store clone in the operator's account (operator; cannot be undone) | none in the site | [new-controller.md#end-a-store-clone-in-the-operators-account](new-controller.md#end-a-store-clone-in-the-operators-account) | [../adr/control-runs-on-the-operators-mac-in-an-account-of-its-own.md](../adr/control-runs-on-the-operators-mac-in-an-account-of-its-own.md) | |
| Check a controller before a converge (`make init`) | none in the site | [new-controller.md#a-second-controller](new-controller.md#a-second-controller), step 4 | [../converge/index.md#fundament-controller](../converge/index.md#fundament-controller) | |
| Bring the carried `known_hosts` to another controller | none in the site | [new-controller.md#a-second-controller](new-controller.md#a-second-controller), step 5 | [../converge/index.md#host-keys](../converge/index.md#host-keys) | |
| Converge one site from two controllers | none in the site | [new-controller.md#two-controllers-one-site](new-controller.md#two-controllers-one-site) | [../converge/index.md#the-run-lock](../converge/index.md#the-run-lock) | |
| Reach a host by ssh (operator; an agent runs `fundament ssh-config` only) | none in the site | [new-controller.md#reach-a-host](new-controller.md#reach-a-host) | [../converge/index.md#fundament-ssh](../converge/index.md#fundament-ssh) | `~/.ssh/config`, `ssh-keygen -R` |
| Place a file on a host or a guest (operator) | none in the site | [new-controller.md#reach-a-host](new-controller.md#reach-a-host) | [../converge/index.md#fundament-cp](../converge/index.md#fundament-cp) | `scp`, `pct push` |
| Install the pinned release | none in the site (reads `release`, `release_sha256` and `release_source` of `site.yml`) | [install-release.md](install-release.md) | [../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli) | |
| First install of a site | the whole site, then `public/` | [first-install.md](first-install.md) | [../converge/index.md](../converge/index.md) | the boundary, the hermetic Ansible settings |
| Take over a hand-made appliance | `hosts/<fw>.yml` | [appliance-takeover.md](appliance-takeover.md) | [../network.md#the-appliance](../network.md#the-appliance) | |
| Put persons on a site's IKEv2 VPN | `segments.yml` `members`, `hosts/<fw>.yml` `opnsense_converge_areas` | [../network.md#vpn-client-certificates](../network.md#vpn-client-certificates), the first time [../network.md#the-first-vpn-of-a-site](../network.md#the-first-vpn-of-a-site) | [../model/segments.md#tunnels](../model/segments.md#tunnels) | WireGuard |
| Keep the appliance's firmware current | none in the site | [appliance-firmware.md](appliance-firmware.md) | [../observability.md#the-appliances-firmware](../observability.md#the-appliances-firmware) | `pkg audit` |
| Review the mesh account | `site.yml` `providers`, `policy.yml` flows from `{mesh: ...}`; the store | [review-mesh.md](review-mesh.md) | [../network.md#the-meshs-management](../network.md#the-meshs-management) | the API's write endpoints |
| Converge the mesh account | `site.yml` `providers` (`prefix`, `members`), `policy.yml` flows from `{mesh: ...}`; the store | [converge-mesh.md](converge-mesh.md) | [../network.md#the-converge](../network.md#the-converge) | taking over a hand-made object |
| Restore from a backup | none, or a service's `restored_copy` | [restore.md](restore.md) | [../model/storage.md#backups](../model/storage.md#backups) | |
| Build or change a site's structure | `catalogue/`, `services.yml`, `identity.yml`, `collections/` | [build-site.md](build-site.md) | [../model/catalogue.md](../model/catalogue.md) | |
| Describe a part of a site that travels | `parts/<part>.yml`; `part: <part>` in the host files of its own machines; not written: the twins' and travelling machines' host files and rows | [describe-part.md](describe-part.md) | [../model/part.md](../model/part.md) | |
| Build a part of a site at home | none in the site; `public/parts/<part>/` for the halves a run generates | [build-part.md](build-part.md) | [../model/part.md](../model/part.md) | the boundary, the store's providers |
| Pack a part of a site before departure | none in the site; `parts/<part>.yml` `homes`, `shares`, `storage` say what is sent | [pack-part.md](pack-part.md) | [../model/part.md](../model/part.md) | `zfs send`, the runner's ssh configuration |
| Write the site's README | `<site>/README.md`; with several sites, the repository's root `README.md` | [site-pages.md#readmemd](site-pages.md#readmemd) | | |
| Write or renew the site's Makefile | `<site>/Makefile`, from `fundament check --makefile-template` | [site-pages.md#the-site-makefile](site-pages.md#the-site-makefile) | | |
| Write the site's own pages | `<site>/doc/`, Markdown beside `site.yml` | [site-pages.md](site-pages.md) | | |
| Publish the user guide of a site | `people.yml` (profile descriptions), `<site>/doc/users/` | [publish-user-guide.md](publish-user-guide.md) | [../model/groups.md](../model/groups.md) | the handbook's pages: the guide carries none of them |

## Reading order for a newcomer

1. This page, then [site-pages.md](site-pages.md) to know what the site's own pages should hold.
2. The site's `README.md`, its own pages, then `fundament doc --serve` (or `--out DIR`) and
   its `index.md`, `hosts/`, `people.md`, `findings.md`
   ([../converge/index.md#fundament-doc](../converge/index.md#fundament-doc)).
3. The site directory's files: [../../model/README.md#a-site-directory-sitessite](../../model/README.md#a-site-directory-sitessite),
   and the table of what is declared and what derived:
   [../../model/README.md#declared-and-derived](../../model/README.md#declared-and-derived).
4. The commands and the run: [../converge/index.md#the-commands](../converge/index.md#the-commands),
   [../converge/index.md#the-command](../converge/index.md#the-command).
5. The model's theme table, [../model/index.md](../model/index.md), then a concept page when a task
   needs it.

## What a site task never needs

- The loader's internals: byte ceilings, link refusals, whole-name patterns
  ([../model/index.md#loading](../model/index.md#loading) past step 8).
- The converge's boundary, snapshot and hermetic Ansible sections: they hold without a site's help.
- The store's providers ([../secret-store/providers.md](../secret-store/providers.md)) and its
  plugins ([../secret-store/ansible.md](../secret-store/ansible.md)), unless a store is being set up.
- The role surface and the option types in [../model/roles.md](../model/roles.md): they bind
  roles, which a site task does not write (a site role aside, [build-site.md](build-site.md)).
- The ADRs under `doc/adr/`: they say why, never what to do.

## The commands

`fundament --help` lists the installed commands; each takes `--help`. A command that works on a
site takes it as the option `--site DIR`, before or after a sub-verb, and never as a positional;
omitted, it is the nearest `site.yml` at or above the working directory, so inside the site
nothing names it. `part` takes the path of a part of a site there, `--site SITE/<part>`.

| Command | Does | Who |
|---|---|---|
| `fundament check [--site DIR]` | load the site, list findings, check site roles, the pin, the lock and the site's own files; `--makefile-template` prints the site Makefile | agent |
| `fundament flows [--site DIR] [--apply\|--baseline\|--accept NAME...] [--prune]` | `policy.lock` and `policy.proposed.yml` against the model | agent |
| `fundament doc [--site DIR] [--out DIR] [--build\|--serve [--port N]]` | the site's documentation from its model, default `.cache/doc`; `--serve` builds it in the user's cache and serves it on localhost until Ctrl-C | agent |
| `fundament doc [--site DIR] --audience users [--out DIR] [--build\|--serve [--port N]]` | the site's user guide, one page per person profile, default `.cache/doc-users` ([publish-user-guide.md](publish-user-guide.md)) | agent |
| `fundament doc [--site DIR] --ssh-config PROFILE FILE` | one profile's ssh client config alone, an administrator's included, written to a new file of mode 0600 outside the site | agent |
| `fundament doc --reference-only [--out DIR] [--build\|--serve [--port N]]` | the release's reference (roles, playbooks, catalogue) and its own docs, no site read | agent |
| `fundament overview [--site DIR] [--runs DIR] [--out FILE]` | one static page: the hosts and which are in sync by this controller's converge reports, the findings, persons and groups ([site-overview.md](site-overview.md)) | agent |
| `fundament clients [--site DIR]` | the OIDC clients the site's issuer carries, to register by hand at an external issuer | agent |
| `fundament names [--site DIR] show\|next\|check\|park\|retire\|departed` | the name pools; `park` and `retire` write with `--apply`; `departed NAME [--from REV]` plans the removal of a host that is no longer in the model | agent |
| `fundament query [--site DIR] domain\|realm\|host HOST\|service SERVICE` | one name of the model per line, for a script that must not write it out; reads the working tree | agent |
| `fundament secret [--site DIR] slots` | the slots the model derives; no store | agent |
| `fundament secret [--site DIR] <op>` | every other store operation ([../secret-store/cli.md#subcommands](../secret-store/cli.md#subcommands)) | operator |
| `fundament converge [--site DIR] [--limit NAME]... [--tags T[,T]] [--check] [--diff] [--no-hubs] [--rekey HOST] [--at HOST=ADDRESS]...` | converge the site from its model (`--rekey` accepts the key one reinstalled host presents, for this run only; `--at` dials a cloud VM at an address and not in its tunnel) | operator |
| `fundament play [--site DIR] COLLECTION.PLAYBOOK [-e KEY=VALUE]... [--check] [--diff] [--at HOST=ADDRESS]...`, `fundament play --list` | a lifecycle playbook | operator; the plays that act on a person, issue or revoke a credential or read a provider's token (`fundament play --list`: `identity.onboard`, `offboard`, `person_status`, `recovery_window`, `issue_certificate`, `rotate_certificate`, `hbac_enforce`, `restore_directory`, `ca_*`, `storage.nfs_crl`, `network.vpn_client_cert`, `network.vpn_groups`, `network.vpn_list`, `network.vpn_sign`, `network.mesh_inventory`, `network.mesh_converge`) and the pack of a part (`storage.pack_part`) are refused in an agent session, `--check` included, as `fundament ca list` and `ca revoke` are; the refusal stops a mistake and is no boundary, a sandboxed agent cannot read the store |
| `fundament part build --site SITE/<part>` | the converges and plays that build a part of a site at home, in order; stops where a human must act and goes on when run again ([build-part.md](build-part.md)) | operator |
| `fundament part pack --site SITE/<part> [--overwrite NAME]... [--check]` | what a part travels with, sent from the site before departure and never back: the newest directory archive, its homes and shares ([pack-part.md](pack-part.md)) | operator; refused in an agent session |
| `fundament controller [--site DIR] check`, `fundament controller [--site DIR] import-known-hosts FILE` | whether this controller can converge the site, one line per prerequisite; another controller's carried `known_hosts` merged in | operator |
| `fundament controller [--site DIR] rename-site [--from-domain OLD] [--check]` | the store, the converge's settings and the run state moved to the key of the site's new base domain; the old items put aside as `<name>.moved`, nothing deleted ([change-base-domain.md](change-base-domain.md)) | operator; refused in an agent session |
| `fundament ssh [--site DIR] HOST [-t] [--at HOST=ADDRESS]... [--rekey HOST] [-- CMD...]` | a shell or a command on a model host as root with the automation key, host keys pinned, never trusted on first use (`--rekey` accepts the key one host with a committed half presents, for this session only); a pct guest on its node | operator; refused in an agent session |
| `fundament ssh-config [--site DIR]` | what a `fundament ssh` session pins for every host; no store, writes nothing | agent |
| `fundament cp [--site DIR] SRC DST [--owner USER[:GROUP]] [--mode MODE] [--delete] [--at HOST=ADDRESS]...` | one copy to or from a model host (`HOST:PATH`) in a `fundament ssh` session; owner and mode set on the host | operator; refused in an agent session |
| `fundament discover [--site DIR]` | unreserved leases on the segments a new machine lands on, over SSH to the DHCP provider | operator |
| `fundament adopt [--site DIR] --class CLASS [--apply]` | a new BMC machine into the model; reads the store | operator |
| `fundament boot [--site DIR] HOST [--to pxe\|bios\|shell] [--list]` | one boot of a host through its BMC | operator |
| `fundament ca client-config [--site DIR]`, `fundament ca list [--site DIR] [LOGIN] [--json]`, `fundament ca revoke [--site DIR] [--host] [--check] <serial\|person>` | the online signer's enrolment contract (JSON); its valid certificates and the appliances' revocation lists ([../identity.md](../identity.md#the-online-signer-step_ca)); a revocation at the signer and the appliances, or with `--host` of a host certificate's serial: into `public/site/ca/revoked.txt` and the CRL to the NFS-over-TLS servers ([../storage.md#nfs_tls](../storage.md#nfs_tls)) and the approval broker's host ([revoke-host-certificate.md](revoke-host-certificate.md)) | agent; operator; operator |
| `fundament person invite [--site DIR] LOGIN [--days N] [--out DIR]` | a one-time code on the terminal and the site bundle for a person's machine ([add-person.md](add-person.md#approval-keys)) | operator; refused in an agent session |
| `fundament person offboard [--site DIR] LOGIN [--check] [--json]` | ends what a person holds at the directory and its CA, the IdP, the signer and the dashboards, then status; exit code is status's ([offboard-person.md](offboard-person.md#the-command)) | operator; refused in an agent session |
| `fundament person status [--site DIR] LOGIN [--json]` | what a person still holds, one row per holder, from every holder whatever their profile says; changes no state of the site or of a holder ([offboard-person.md](offboard-person.md#what-a-person-still-holds)) | operator; refused in an agent session |
| `fundament person enrol [--site DIR] FILE [--out DIR] [--in-person]` | the keys a person's machine sent back, checked against the code, into `persons.yml`; runs `fundament check`, never commits; with a VPN, has the signer sign the request and writes `<login>-<site>.vpn` | operator; refused in an agent session |
| `fundament person vpn-cert [--site DIR] LOGIN REQUEST [--out DIR] [--at HOST=ADDRESS]` | on a site with a `ca` service: has the signer sign a VPN signing request from a file, without an enrolment, and writes the certificate and `site-ca.pem` ([../network.md#a-certificate-from-a-request-in-a-file](../network.md#a-certificate-from-a-request-in-a-file)) | operator; refused in an agent session |
| `fundament iso build [--site DIR] [--release R]`, `fundament iso usb [ISO]` | the site's autoinstall ISO; writing it to a stick | operator |

Twenty-one commands in the entry-point group `fundament.commands`, plus `--version`.
