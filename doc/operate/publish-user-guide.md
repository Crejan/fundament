# Publish the user guide of a site

*Task.*

`fundament doc --audience users` writes the site's user guide: a start page and one page per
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
| How you log in: a config for your ssh (only where it reaches a login host behind the entry; on an administrator's page the command alone) | `ssh/<profile>.conf` and how it is installed: the entry's names without a jump where the profile logs in there, and each login host of the next section the rules admit a way to, by its name in the site's DNS and its short name; which of them it reaches without the entry and from where, which it leaves out and why |
| Where you may log in | `access`: each class (or every host) that admits one of the groups, with its converged hosts that have the site's accounts: on a directory site the realm's members and the directory server, else those that render the local users or run the hosted directory's client |
| What you may do there | the grants naming the groups, as `sudo` commands; the entitlements they stand for (`user_text`); every param of a service that names them (`user_rights`) |
| Your data | the shares mounted where the profile logs in (home, scratch, others) with the quotas and how their datasets are kept (snapshots, backups); the shares of a server every person has an account on |
| Desktops and workstations | the `dcv` seats whose seat group the groups hold (with a `seat-manager`, only the seats it offers: providers on its trusted segments, a booking estate's node class aside; `seat_manager_seats`; with a `place`, the providers outside that node class), the `seat-manager` or `place` they may reserve at, the booking estates whose group they hold |
| Your accounts elsewhere | the deliveries the profile switches on, the servers that hold an account for every person, the relying parties the groups pass |
| What your agents may do (only where there is a service for agents that names one of the groups) | each such service with the URL an agent reaches it by; the pinned release of `pledge` (`client_release`) and how it is set up ([../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)) |
| Web services | every publication the groups pass, by address |
| Whom to ask | `site.yml` `contact`, then the site's `help.md` |

A section the model has nothing for says so in a sentence. What the model cannot say (how to get
an account, how to set up a client, the house rules) belongs in the site's pages above.

A profile's ssh config in the guide is as public as its page and holds no more: no key, no login
name, no address, no host the page does not name, nothing that runs a program. Where one name in it
would stand for two hosts, the command refuses with both and writes no tree.

The way to each login host is what the rules admit to its `ssh` endpoint, judged as the controller's
connection is (the host's own firewall and the appliance's, a deny included, a forced-command
account's flow left out), in this order:

| ssh is admitted | In the file |
|---|---|
| from the first host of the entry the profile logs in on | through the entry |
| else from a segment the groups' members may be on or a VPN pool they hold | directly; the page names those networks |
| else from the carrier of the model's own jump (`guests.connection`: a guest whose segments the controller does not route), where one of the rows above reaches the carrier | through the carrier, by its name in the file |
| from none of these | not in it; the page says so in a sentence, and whether it is reached from the admin network |

It names the host by a name of the site's DNS that leads to an address which admits the way, one on
a segment the profile's people may be on before a management zone's. A host without one is left
out: nothing on a carrier maps a guest's name, `base` and the node write a host's names into its
own `/etc/hosts` alone. A guest on a segment without a zone gets a name with a row in its host
file, `names: [{name: <label>, at: <the segment the carrier is admitted on>}]`: the guest's own
name, or another (`<guest>-ssh`) where a publication of a proxy holds that one, since
`fundament check` then refuses the row with `duplicate name`. The person types the guest's short
name either way: its block carries both. A jump logs in where it passes, so a host of the entry
that `access` does not admit the profile to is no entry for its file: without one left, the file
holds the direct and the carried ways alone, and the rest is not reachable. A firewall outside the
model is not judged.

A person who has an older ssh file for the site (from before the guide, or written by hand) removes
it or has it come after this one; the page says so, since ssh takes the first value for a keyword.

The guide carries no ssh config of an administrator's profile, one with a group `access: all`
admits. `fundament doc --ssh-config PROFILE FILE` writes it, as it does any profile's: to a new
file of mode 0600, refused inside the site directory and inside a tree `fundament doc` wrote or
writes by default, and never over an existing file. It reads the model alone and prints how the
file is used, what it reaches without the entry and what it leaves out.

## A part of the site

A part ([../model/part.md](../model/part.md)) has no guide of its own: the site's holds it. A
person reaches it from home through the site's entry and the part's node, which forwards a port at
its address at home to the ssh of a provider of the part's `ssh-bastion` service, its gate (a twin
of the site's entry, as a rule). The part's file states that forward under `services`, on the
entry's row, with a segment of the site's prefix the node holds an address on and a source holding
the site entry's address:

```
segments: {<home segment>: {role: internal, prefix: <prefix of the site's segment>}}
attachments: {<home segment>: {<the node's index at home>: {owner: <node>, interface: <bridge>}}}
services:
  <entry service>:
    type: ssh-bastion
    provided_by: {host: <gate>}
    segments: [<segment of the part>]
    forwards: [{endpoint: ssh, via: <node>, segment: <home segment>, port: <n>, from: <source>}]
```

- **Its block in a profile's ssh config**, where the profile logs in at the site's entry and at
  the gate: the gate at the node's name in the site's DNS on the forwarded port, through the site's
  entry; each of the profile's login hosts in the part that the part's rules admit ssh to from the
  gate, through it. A twin or a travelling machine has its original's names, which the site's
  block holds, so a person types `<part>-<host>` for it; the part's own hosts keep their names.
  A name that would still stand for two hosts is refused as above. The way is judged where the
  entry and the node's address at home share a segment of the site: across the site's appliance
  the file names no way into the part. The part's own networks give no direct way: the file is for
  the person at home.
- **Its page, `parts/<part>.md`**, "bring your data home": what must be up; the host keys to
  compare, each the part's half (`public/parts/<part>/host/<host>/ssh-host-key.pub`) under the
  name a person types and the one ssh asks about (the gate's `[<node's name at home>]:<port>`);
  and the rsync lines. Your home from the gate, once, for whoever logged in there; how many
  persons of `homes` had theirs sent out with content, no login named; each shared account of
  `homes` from the part's own host the gate reaches where `access` admits the account's groups,
  in a second hop as the account; each share of `shares` the gate mounts by a class of its own
  and nothing mounts read-only (export, mount options, binds). The share that holds the homes
  (its dataset the homes parent, or mounted at `/home` or under it) gets no line of its own.

## Commands

| Who | Command | Expect |
|---|---|---|
| agent | `fundament doc --audience users --out DIR` | `doc <site>, the user guide: <n> pages in DIR`; `DIR/docs/index.md`, `DIR/docs/profiles/<profile>.md`, `DIR/docs/ssh/<profile>.conf` and `DIR/docs/parts/<part>.md`; nothing written into the site |
| agent | `fundament doc --audience users --serve` | the guide served on localhost, built in the user's cache (`<site>-users-<digest>`) |
| agent | `fundament doc --audience users --out DIR --build` | the static tree in `DIR/site` |
| agent or administrator | `fundament doc --ssh-config PROFILE FILE` | `doc <site>: the ssh config of <profile> in FILE, mode 0600`, then how it is used; exit 2 and nothing written for a path of the site or a tree, an existing file, a profile without one |
| operator | `fundament play edge.publish_docs -e host=<portal> -e docs_publish_site=<name> -e docs_publish_tree=<absolute DIR>/site` | the tree under the `static-site` service's `sites` entry `<name>`, whose `auth` decides who reads it ([../edge.md](../edge.md)) |

Without `--out` the guide goes to `.cache/doc-users` of the working directory, beside the
handbook's `.cache/doc`; keep both out of the site's tracked files. Publish the guide under a
`sites` entry of its own, never into the handbook's.
