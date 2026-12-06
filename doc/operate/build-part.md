# Build a part of a site at home

*Task.*

A part of a site ([../model/part.md](../model/part.md)) is built at home, on its own node,
by one command that is run again until it says `built`:

```
fundament part build --site SITE/<part>
```

It orders the converges and plays a first install runs
([first-install.md](first-install.md#the-order-of-the-first-hosts)), each as a run of the part
alone: the load and the store's view are the part's, and no host of the site is reached. It
adds no run of its own, no secret and no transfer: what comes from the site is sent by the
second verb, `fundament part pack --site SITE/<part>` ([pack-part.md](pack-part.md)). Given the
site's path it refuses and names the form. Code: `fundament_cli.part`.

## Before the first run

What a first install needs ([first-install.md](first-install.md#before-anything-runs)), with
the part's path where a command takes the site: the part's file checked and committed, its
`parts/<part>.lock`, its automation key (`fundament secret init --site SITE/<part>
site/automation-key`), its imported slots, the node installed by hand with that key in root's
key file.

## The steps

| Step | What runs | By hand where it stops |
|---|---|---|
| The node | `fundament converge --site SITE/<part> --limit <node> --no-hubs`; it creates the part's guests | an image whose `source` is a path or a volume is not fetched: put it on the node |
| Each router VM | `fundament play --site SITE/<part> network.opnsense_build -e fundament_firewall=<router>` | |
| Each restored copy of the directory (`restored_copy`) | `fundament converge --site SITE/<part> --limit <host> --no-hubs` | the copy holds no realm: the pack, which sends the archive, then the restore play |
| Each share of `shares` but one of a homes parent | nothing: its content comes with the pack | the pack; by hand where the share names no dataset |
| The twins | one `fundament converge --site SITE/<part> --limit <twin>... --no-hubs`, the tiers in their order | |

Each run prints its own report and keeps its outputs as any run does
([../converge/index.md#the-report](../converge/index.md#the-report)). `--no-hubs`: the build
converges every host it builds in full, and a hub of a limited run may not exist yet.

## Where it stops

The build stops at the first of these, prints what follows and how to go on, and exits with
the status named.

| Stop | Exit | A human does |
|---|---|---|
| A host key of the part is pending, before the first step: the finding `fundament check` prints for the part, the hosts named | 3 | `fundament secret init --site SITE/<part> host/<host>/ssh-host-key` for each, commit `public/parts/<part>/` |
| A run fails | the run's | what its report says ([failed-converge.md](failed-converge.md)); after a run that generated values, commit the public halves its `commit:` lines name, or the next run is refused |
| The node's converge fails at a guest whose image is not on the node | 1 | the image at its `source` on the node (`fundament cp --site SITE/<part> <file> <node>:<path>`); the stop names the image and the guests |
| A restored copy's converge fails: it has no realm | 1 | `fundament part pack --site SITE/<part>`, which sends the site's newest full archive with its `.versions` file onto the dataset behind the copy's backup directory and prints the restore: `fundament play --site SITE/<part> identity.restore_directory -e host=<host> -e archive=<ipa-full-...>` ([pack-part.md](pack-part.md), [restore.md](restore.md)). By hand into that directory, which the failed task names, where no dataset holds it |
| The node's converge fails at a guest that binds a `received` dataset | 1 | `fundament part pack --site SITE/<part>`, which creates it; then the build again |
| A share's content | 3 | `fundament part pack --site SITE/<part>` where the share names a dataset, which the stop names; else bring it to the twin that serves the share, which the stop names with the export |

A host that presents another key than its committed half is refused by its run with exit 3,
as in any run: check the fingerprint, then `fundament converge --site SITE/<part> --limit <host>
--rekey <host>`
([first-install.md](first-install.md#b-what-trust-does-a-first-contact-get)). A router VM
whose host file does not say `disposable: true` is refused by its play.

## A second run

- A converge and a play are idempotent and ask their hosts: the build keeps no record of
  one and runs each again, at the commit the checkout is on now, and they change nothing
  that is done. The run that ends `built` ran every step at one commit.
- A share's content is seen by no host. The build shows that act once, keeps it in the part's
  run state (`<state>/build.json`, by the part's key, never in the site's directory;
  [../converge/index.md#controller-settings](../converge/index.md#controller-settings)) and
  takes it as done when it is run again. Each later build names it on a `taken as done by
  hand` line, with the file to remove where the act is due again.
- A record that cannot be read says so, and no act counts as done: the act is shown again.
- The restore is never run by the build. A copy that holds a realm passes its converge and is
  not restored again.

## What it leaves

`built` is followed by one `left to a hand` line for each of the part's own machines beyond
its node and its router VMs, with its converge command, and for an appliance that is no
router VM, with its play. A twin presents a host key of its own, never its original's.
Homes are sent by the pack, at home and again before departure, not by the build.

## Who does what

- **Operator:** the build, each act by hand, the commits of `public/parts/<part>/`.
- **Agent:** the part's file and its check ([describe-part.md](describe-part.md)); never the
  build: it runs converges and plays.

## Concept page

[../model/part.md](../model/part.md).
