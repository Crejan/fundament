# Probes

Verification before build (secret store design, section 11). Each probe
prints one line per step; none prints a secret value.

## Keychain

`keychain.py <add|read|delete|size|matrix> [--variant V] [--access-group G]`.
Variants: `dp-sync` (data-protection keychain, synchronisable; the
default), `dp`, `sync`, `legacy` (login keychain). `--codes` prints the
status map.

Run on a real Mac, outside any sandbox (in this harness: prefix `!`):

1. `! python3 tools/probe/keychain.py matrix` - status per variant, no group.
2. `! python3 tools/probe/keychain.py add --access-group <TEAMID>.<group> --keep`
   with the shared Passwords group's access group. Look for the item
   (service `fundament/probe`) in the Passwords app.
3. Background read, no TTY: `! nohup python3 tools/probe/keychain.py read
   < /dev/null > .cache/probe-keychain/bg.log 2>&1 &`, then read the log.
   Also as a launchd job: `! launchctl submit -l org.example.probe -o
   $PWD/.cache/probe-keychain/ld.log -- /usr/bin/env python3
   $PWD/tools/probe/keychain.py read`, read the log, then
   `! launchctl remove org.example.probe`. Note any prompt.
4. On the second Mac (second admin, same group, after sync): `! python3
   tools/probe/keychain.py read --access-group <same>` - status and
   "probe value yes".
5. `! python3 tools/probe/keychain.py size [--variant V]` on the variant
   that worked; then `delete` with the same flags.

| variant | add status | visible in Passwords | synced, byte-identical | background read | size limit |
|---|---|---|---|---|---|
| dp-sync, no group | | | | | |
| dp-sync, group | | | | | |
| dp | | | | | |
| legacy | | | | | |

Observed inside the agent sandbox (not a real-Mac result): every
data-protection variant `-34018 errSecMissingEntitlement` on add and
delete, `-25300` on read; `legacy` add `-60008 errAuthorizationInternal`.

## git-crypt transaction

`gitcrypt.py [--work DIR]` (default `.cache/probe-gitcrypt`, wiped, so it
must lie inside this checkout's `.cache`): a bare remote refusing non-fast-forward
pushes, clones `a` and `b` unlocked with one exported key, `**` encrypted
except `.gitattributes`, `README` and `public/**`. Cases a-g must all print
PASS; here they do. The probe flocks the product's lock file, so it waits
for nothing and blocks nothing it should not.

On the real remote, two controllers, each with an unlocked clone of the
store: `gitcrypt.py --clone <clone> --ref probe/<x> --commit-random-value
[--hold 20]` runs one gated init (random value, never printed) and prints
the outcome, the pending count and HEAD. The flag is required: the probe
commits and pushes that value into the real store. Delete the `probe/` refs
afterwards. A clone ahead of its upstream is refused: the probe checks no
pending blob for plaintext, the product does before every push.

- a: start both within the hold, refs `probe/one` and `probe/two`; both
  print `pushed`, the remote's log is linear, nobody forced.
- b: the same with one ref on both; one `pushed`, the other `conflict`
  with tree clean, pending 0 and HEAD at the remote's tip.
- d: cut the network during the hold; expect `committed, not pushed`,
  pending 1; restore; the probe now refuses the clone; one product write
  (`fundament secret`) pushes the pending commit after checking its blobs:
  pending 0, both on the remote.

What differs there: the push crosses the network (latency widens the race
window, so a and b may need a few tries to collide); a rejection may come
from the server (branch protection, a hook) rather than non-fast-forward,
and must still leave the commit pending, never forced.

| case | result | evidence |
|---|---|---|
| a | | |
| b | | |
| d | | |
