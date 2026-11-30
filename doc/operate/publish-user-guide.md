# Publish the user guide of a site

*Task.*

`fundament doc SITE --audience users` writes the site's user guide: a start page and one page per
person profile of `people.yml`, for the people who use the site rather than run it. It is a tree
of its own, never mixed with the handbook: the firewall plans, flows, addresses, secret slots and
findings stay in the administrator's tree. A page says what the site is set up to give a profile's
groups; there is no page per person, since it would publish names and, on a directory site, the
directory holds the memberships ([../converge/index.md#fundament-doc](../converge/index.md#fundament-doc)).

## Files

- `people.yml`: each profile's `description` (the start page's table), `groups`, `deliveries`
  and `quotas`.
- `identity.yml` `access`, `grants`, the groups' `description`; `services.yml` publications and
  params; `storage.yml` shares; `segments.yml` VPN `members` and captive portals; `site.yml`
  `contact`. Nothing here is written for the guide alone: it reads what the converge reads.
- `<site>/doc/users/`: the site's own pages for its users, each optional, copied into this tree
  only: `getting-an-account.md`, `clients.md` (how to install and set up the VPN and desktop
  clients), `rules.md` (house rules), `help.md` (whom to ask, support hours, how to reset a
  credential). The start page lists the four first, then any other page there by its title
  ([site-pages.md#users](site-pages.md#users)).
- A site's own service type a user meets: its `user_text` and `user_rights` in
  `catalogue/service-types.yml` ([../model/services.md#what-a-type-carries](../model/services.md#what-a-type-carries));
  without them the guide names the type's services alone.

## What a profile page says

| Section | From |
|---|---|
| How you log in | the backend and realm, the login methods of the profile's persons, the `ssh-bastion` entry and the person networks its flows admit, the VPN segments whose `members` the groups hold, the realm's certificate profiles, the captive portals, the IdP's address |
| How you log in: a config for your ssh (only where the profile logs in on a host behind the entry) | `ssh/<profile>.conf` and how it is installed: the entry's names without a jump, and each login host of the next section, by its name in the site's DNS and its short name, through the entry's first name |
| Where you may log in | `access`: each class (or every host) that admits one of the groups, with its converged hosts |
| What you may do there | the grants naming the groups, as `sudo` commands; the entitlements they stand for (`user_text`); every param of a service that names them (`user_rights`) |
| Your data | the shares mounted where the profile logs in (home, scratch, others) with the quotas and how their datasets are kept (snapshots, backups); the shares of a server every person has an account on |
| Desktops and workstations | the `dcv` seats whose seat group the groups hold (with a `seat-manager`, only the seats it offers: providers on its trusted segments, a booking estate's node class aside; `seat_manager_seats`), the `seat-manager` they may reserve at, the booking estates whose group they hold |
| Your accounts elsewhere | the deliveries the profile switches on, the servers that hold an account for every person, the relying parties the groups pass |
| What your agents may do (only where there is a service for agents that names one of the groups) | each such service with the URL an agent reaches it by; the pinned release of `pledge` (`client_release`) and how it is set up ([../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)) |
| Web services | every publication the groups pass, by address |
| Whom to ask | `site.yml` `contact`, then the site's `help.md` |

A section the model has nothing for says so in a sentence. What the model cannot say (how to get
an account, how to set up a client, the house rules) belongs in the site's pages above.

A profile's ssh config is as public as its page and holds no more: no key, no login name, no host
the page does not name, nothing that runs a program. Of a host's names in the site's DNS it takes
one on a segment the profile's people may be on; a management zone's only where the host has no
other. Whether the entry reaches that name on ssh is the site's flows, not the file. Where one name
in it would stand for two hosts, the command refuses with both and writes no tree.

## Commands

| Who | Command | Expect |
|---|---|---|
| agent | `fundament doc SITE --audience users --out DIR` | `doc <site>, the user guide: <n> pages in DIR`; `DIR/docs/index.md`, `DIR/docs/profiles/<profile>.md` and `DIR/docs/ssh/<profile>.conf`; nothing written into the site |
| agent | `fundament doc SITE --audience users --serve` | the guide served on localhost, built in the user's cache (`<site>-users-<digest>`) |
| agent | `fundament doc SITE --audience users --out DIR --build` | the static tree in `DIR/site` |
| operator | `fundament play edge.publish_docs -e host=<portal> -e docs_publish_site=<name> -e docs_publish_tree=<DIR>/site` | the tree under the `static-site` service's `sites` entry `<name>`, whose `auth` decides who reads it ([../edge.md](../edge.md)) |

Without `--out` the guide goes to `.cache/doc-users` of the working directory, beside the
handbook's `.cache/doc`; keep both out of the site's tracked files. Publish the guide under a
`sites` entry of its own, never into the handbook's.
