# Pack a part of a site before departure

*Task.*

What a part of a site ([../model/part.md](../model/part.md)) travels with is sent by one command,
before departure and whenever the site changed:

```
fundament part pack --site SITE/<part> [--overwrite NAME]... [--check]
```

From the site to the part and never back: the site's newest full directory archive onto the backup
storage of the part's restored copy, each home of the part's `homes`, each share of its `shares`
but one of a homes parent.
It is one run of the part (`storage.pack_part`) that reaches one host of the site beside it. It
converges nothing and sets nothing: the node's uplink is its host file's and needs a converge only
where the venue's cable takes the home port ([take-node-to-venue.md](take-node-to-venue.md)), and
the restore of the directory is a human's. Code: `fundament_cli.pack`, `fundament_model.pack`; the
role: [../storage.md#pack](../storage.md#pack).

## Before the first pack

- The part's node is converged ([build-part.md](build-part.md)) and its pool unlocked by hand
  (`fundament ssh --site SITE/<part> <node> -t`, then `fundament-guests-up`, or `zfs load-key` and
  `zfs mount -a`). No passphrase, the archive's or a pool's, is held or asked for by the product.
- The model names datasets: a homes parent (`homes`) in the site's `storage.yml` and in the part's
  `storage`; a `dataset` on each share of `shares`, stated by the part too (the homes share's is
  that parent, and the pack sends nothing of it but the listed homes); the dataset mounted at
  the directory server's backup directory, in the site and in the part. All of one side lie on one
  host, reached by ssh itself, its host key's half committed. What no dataset holds is named
  `left to a hand` and is not sent.
- Each share's dataset on the part, but a homes parent, is stated `received: true`
  ([../model/storage.md](../model/storage.md#pools-and-datasets)), and so is a row the part
  states of a listed home, for instance for a snapshot policy of its own; a listed home needs no
  row. The first pack creates each. One the
  node's converge creates is empty and refuses the pack whole; `fundament check` names it
  ([../model/findings.md#finding-part-creates-pack-target](../model/findings.md#finding-part-creates-pack-target)).
  A `received` dataset takes only a snapshot policy it states itself: a snapshot taken on the
  part reads as written there.
- The controller reaches both ends at once, each at the address a run of its own load connects
  to: it stands on the site's network and on the part's.

## What it does, in this order

| Step | What | Refused, with nothing sent |
|---|---|---|
| Both ends | each asked at its address, strict on the host key its own load commits; the site's host admits the site's automation key, the part's the part's | an end that does not answer with that key |
| Every question | the archive's target and each dataset's parent on the part; the snapshots both ends hold; what the part wrote since | a target that is not a mounted, unlocked, encrypted dataset backing its path; a dataset the part holds without a snapshot of the site's, never destroyed and never rolled back; a home or a share written on the part since it was last sent |
| The archive | the newest `ipa-full-*` with its `.versions` file, through one pipe on the controller, digested at both ends; one the part holds whole is not sent again | a copy whose digest differs |
| Each home, each share | a snapshot `fundament-pack_<time>` on the site, then a plain ZFS stream, incremental from the newest snapshot both hold; the part's own key encrypts what lands | a dataset that did not land encrypted under the part's own pool |
| The record | `<state>/pack.json`, in the part's run state on this controller: what the part holds, and when it was sent | |

`--check` asks every question, refuses what a pack refuses and sends nothing. A home or a share the
part wrote to is named in the refusal with its switch, `--overwrite home/<login>` or
`--overwrite share/<name>`: its copy on the part is then rolled back to what was last sent. Bring
home what is to be kept first ([publish-user-guide.md](publish-user-guide.md#a-part-of-the-site)).

## After it

- The pack prints the restore and never runs it: `fundament play --site SITE/<part>
  identity.restore_directory -e host=<copy> -e archive=<ipa-full-...>` ([restore.md](restore.md)).
- `fundament check` says whether the part is fresh: a `part <part>: finding:` line for each
  home, share with a dataset or archive the part's file asks for and no pack of this controller
  sent, and for an archive older than the time within which the site's job writes a newer one
  ([../model/findings.md#finding-part-not-fresh](../model/findings.md#finding-part-not-fresh)).
  The record is this controller's: on another one every line reads `never sent`.
- A run that fails keeps what it sent before; the next pack goes on from the snapshots both hold.
- Each pack leaves its `fundament-pack_<time>` snapshot on both ends; nothing prunes them, and
  the newest both hold is the base of the next.

## Hand check

No test moves data: the pack is proved on a real node, recorded with property, date, product
commit, environment and result. On the controller, in the site's checkout on `main`, unless a step
names a host; `<src>` and `<dst>` are a home's dataset as the `from` and `to` hosts name it.

| Property | Do | Expect, and what must not happen |
|---|---|---|
| A dry run sends nothing | `fundament part pack --site SITE/<part> --check` | the `from` and `to` lines with two addresses; `checked, nothing sent`, exit 0. On the `from` host `zfs list -t snapshot <src>` shows no new `fundament-pack_`; no `pack.json` appears |
| A locked pool is refused | on the node, its guests stopped: `zfs unmount -a`, `zfs unload-key -r <pool>`; the pack | `is not a mounted, unlocked, encrypted dataset ... Nothing was sent`, exit 1. On the node nothing new under the target's path; then unlock and start the guests |
| It lands encrypted | the pack | `sent:` lines, `packed`, the restore printed and not run. On the node `zfs list -H -o encryption,keystatus,encryptionroot <dst>` reads a cipher, `available`, a root of the node's pool; the archive and its `.versions` lie in the copy's backup directory |
| Nothing is sent back | on the `from` host `zpool history <pool>` | since the pack only `zfs snapshot ...@fundament-pack_<time>`: no `receive`, `rollback` or `destroy`; the archive directory there is unchanged |
| A second pack is an increment | the pack again | each stream `(incremental)`; the archive `already, byte for byte` |
| The part's own data stops it | on the node `touch <home>/hand-check`; the pack | a refusal naming `home/<login>` and `--overwrite home/<login>`, exit 1, no new snapshot on the `from` host; the file still there. With the switch it is sent and the file is gone |
| A dataset never received stops it | a login added to `homes`, on the node `zfs create <its dataset>`; the pack | `shares no snapshot`, exit 1; the dataset still there with what it held |
| A twin is never its original | a part whose restored copy is a twin; the pack | two different addresses on the `from` and `to` lines; on the site's directory server the backup directory lists what it listed before |
| Check says which | `fundament check`; then a login added to `homes` | no `never sent` line; then one, naming that home |
| An agent session is refused | `CLAUDECODE=1 fundament part pack --site SITE/<part>` | `is the operator's`, exit 2, no host asked |

## Who does what

- **Operator:** the pack, the unlock, the restore, the hand check.
- **Agent:** the part's `homes`, `shares` and `storage` rows and their check
  ([describe-part.md](describe-part.md)); never the pack: it starts a play.

## Concept page

[../model/part.md](../model/part.md).
