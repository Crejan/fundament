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

## Seat on Ubuntu 26.04

`seat_2604.py`: the hand test of [the proposed seat record](../../doc/adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md#the-hand-test-on-one-workstation),
steps 0 to 7, all in ONE log file. Each step has its number, every command with its output, and `as expected`
or `DIFFERS` with the line; a step that differs stops the run and names what to try next. People answer what
only a screen shows, and their answers are logged. Connect tokens, passwords and tickets are cut from every
line, the license is never read and `dcv.conf` is not dumped; the log still names users, hosts and versions.

What it needs:

- **One workstation of a site**, installed with Ubuntu 26.04 and converged with the product commit that holds
  the seat units (`fundament converge` for the host, from the Mac, as for any host), with its seat GPU, the
  NVIDIA driver loaded and `dcvserver` running. Run the test **after a fresh boot**: step 1 reads what the boot
  made.
- **A person at the workstation's own screen and keyboard** (steps 2, 3 and 5) and **a DCV client** on another
  machine that reaches the seat (steps 3, 4 and 5).
- **Two accounts that are members of the seat group**: the one that logs in, and a second whose claim must be
  refused. Passwords are typed at the greeter, never into the script.
- On the workstation: `sudo apt install mesa-utils` (the script says so if `glxinfo` is missing; `xhost` comes with
  the role).
- The seat's manager account on the host, the value of `FUNDAMENT_MANAGER_ACCOUNT` in `/etc/fundament/seat.conf`
  (empty: a seat that has no manager account cannot take steps 5, 5a and 5r through this script).

Run it:

1. On the Mac, in the product's checkout, copy the script to the workstation:
   `scp tools/probe/seat_2604.py <workstation>:/tmp/seat-hand-test/seat_2604.py` (make the directory first with
   `ssh <workstation> mkdir -p /tmp/seat-hand-test`).
2. On the workstation, as an administrator, in `/tmp/seat-hand-test`:

   ```
   sudo python3 seat_2604.py --user <login> --second-user <other login> --manager <manager account> \
       --commit <the product commit the site is pinned to> --bundle-url <the bundle URL of the converge> \
       [--ticket] [--nfs-sec <flavour>] [--site-step <program for step 7>]
   ```

   `--ticket` where the seat's users are realm members (step 5 then expects a ticket), `--nfs-sec` the flavour
   step 6 must find in the home's mount options (`krb5p`, for example), `--site-step` a program of the site run
   as that user (a GPU program of its own, the camera SDK's viewer); without it step 7 is logged as not run.
3. Answer what it asks, at the screen or at the client. It stops at the first step that differs.
4. Step 5 runs in the seat's own login mode; `5a` runs it again in the other one by changing the seat's
   `FUNDAMENT_LOGIN_MODE` in `/etc/fundament/seat.conf` for that cycle and restoring it afterwards. After the
   run, reboot the workstation and run `sudo python3 seat_2604.py <the same options> --steps 5r`: the claim and
   release once more after a reboot, appended to the same log.

What to expect: the end of each step reads `step <n>: as expected`; a refusal or a stop reads `DIFFERS: ...` and
`STOPPED at step <n>. Next: ...`, with the log's last section holding the journals of LightDM, `dcvserver` and the
user's session units and the tails of LightDM's, Xorg's and DCV's logs. `--steps 0,1` runs a part
(default `0,1,2,3,4,5,5a,6,7`).

Send back the one file `/tmp/seat-hand-test/seat-2604-<hostname>.log`. Before sending, look at
`grep -i -E 'password|token|ticket' <log>`: the question that tells you not to type a password matches, and every
other hit must show `[cut]` where a value would stand; a value there is a defect of the script, to report with
the file left unsent. Nothing else of the host is copied. The mount of the user's home and the account names are
in the log.

## Controller account, closing the store, hand check

Three scripts for the operator's Mac, with `handlib.py` beside them (copy all four together).
Stdlib only, Python 3.9 (the command line tools' `python3`). Each refuses where `CLAUDECODE` is set,
checks its preconditions before it changes anything, writes ONE log under
`~/Library/Logs/fundament/`, ends the log with `RESULT: PASS` or `RESULT: STOPPED at "<step>":
<reason>`, cleans up on every exit, takes `--dry-run` where it changes something, and logs no
secret, key or passphrase (age's ten words appear on the terminal only; a typed passphrase goes
from the terminal to `age` and passes no script). The page
[doc/operate/new-controller.md](../../doc/operate/new-controller.md) names each one's command and
what to expect. What they run as the controller account is found on that account's
[own PATH](../../doc/operate/new-controller.md#the-accounts-own-path), never the caller's.

| Script | Where | What |
|---|---|---|
| `controller_account.py --controller C (--release V --checksum S --source U \| --trial X --product-repo R)` | the operator's account, an administrator | the controller account (checked, or made behind `--create-account`), its home mode, `sudo -u C -H true`, the Touch ID line for sudo (`--enable-touch-id-sudo`), then as C: the pinned release from its published wheels (`install_release.py`) or the trial commit built from R (a local path of R goes over as a git bundle in the scratch directory, never read by C), git-crypt and age, the settings directory, the hand scripts copied to `~/.local/share/fundament/hand/` |
| `install_release.py --release V --checksum S --source U` | the operator's account, or the controller's (the set-up calls it) | the published release of the product installed as a uv tool, every file checked against the SHA256SUMS the site pins; nothing is installed unless all pass |
| `store_closing.py [--key <site>.<base domain>] [--site S]` | the controller account, the store unlocked | the passphrase copy (`key.passphrase.age`, committed and pushed), the Secure Enclave wrapping and the `unlock` setting; refuses where either exists; ends with the hand check's and a run's command |
| `controller_check.py --controller C --site S --checkout K` | the operator's account | the six properties of the hand check as one record; asks the person for what only they see |

Their landing check is `tests/test_hand_scripts.py`, which runs them against the stand-in Mac of
`tests/hand_mac.py`. Only a Mac shows what the page lists under "What was and was not run".

## The end of a store clone in the operator's account

`store_end.py` (with `handlib.py` and `controller_check.py` beside it): removes the clone of a
store, and what holds its key, from the operator's account once the store lives in the controller
account. It cannot be undone. The command, its three conditions and what it removes:
[doc/operate/new-controller.md](../../doc/operate/new-controller.md#end-a-store-clone-in-the-operators-account).
Its landing check is part of `tests/test_hand_scripts.py`, and `tests/cli/test_controller_cli.py`
holds the lines it reads to the real `fundament controller check`. Not tried on a Mac.

## The touch of the controller account

`touch_probe.py`: whether a Secure Enclave key of the controller account answers a touch, and in
which kind of run. Run once, in your own account, an administrator, at the Mac's own screen, in the
product's checkout, with `age` and `age-plugin-se` installed (Python 3.9, `handlib.py` beside it):

```
python3 tools/probe/touch_probe.py
```

(`--controller C` where the account is not `controller`.) It says beforehand what to watch, finds its
stage and runs what that stage can show: 1 started with `sudo`, the account not logged in; 2 with
`sudo`, logged in; 3 under `sudo launchctl asuser`; 4 in the account's own session. Each run tries
throwaway keys with access control `none` and `any-biometry` and removes them; nothing of the store
is touched. Where only a person can go on (log the account in by fast user switching, add one
finger, switch back without logging out, type one short command in its Terminal) it prints the step,
and the same command run again goes on. It stops at the first run that decides. About 10 minutes.

One log, `~/Library/Logs/fundament/touch-probe.log` (public data only; run 4 writes its own in the
controller account, which the next run reads); `--again` sets earlier results aside. The end lists
`result <run> <access control>: <what happened>` and, once known, the meaning, by the
`any-biometry` lines:

| Last line | What worked | Meaning |
|---|---|---|
| `the answer is known: as-is` | run 1 or 2 | the touch works with the run command as it is |
| `the answer is known: asuser` | run 3 only | the run command needs `sudo launchctl asuser` |
| `the answer is known: own` | run 4 only | a touch needs the account's own session at every run |
| `the answer is known: none` | none of 2, 3 and 4 | no touch with a key of that account |
| `this stage is done` | not known yet | do what NEXT says, then the same command |

Its landing check is part of `tests/test_hand_scripts.py` (what it decides from the commands'
outputs). Not tried on a Mac: every command's behaviour there.

## How the PATH entries of macOS's cryptexes lie

`path_reading.py` (with `handlib.py` beside it): a reading, no check and no verdict, of the
directories `fundament controller check` names as ones another account can put a program into
(`/System/Cryptexes/App/usr/bin` and the three `.../codex.system/bootstrap/...` entries), of every
entry on the way to each, and of the cryptex entries of the PATH that `/usr/libexec/path_helper`
prints. For each: whether it exists, its type, owner, group, mode, flags and access control list,
its device, whether it is a mount point or lies on one and that mount's options (read-only,
sealed); then who mounted the cryptex images (`cryptexd`, `hdiutil info`, `diskutil info`) and the
members of the group `daemon`. It changes nothing and takes a few seconds. In the operator's own
account, on the Mac, in the workspace checkout after `gastown/sync --apply`:

```
bash <(git show agent/main:gastown/hand) fundament tools/probe/path_reading.py
```

Its last line is the log's path (`~/Library/Logs/fundament/path-reading-<time>-<pid>.log`); send that
one file back. The log names accounts and paths of the Mac; it holds no secret. Its landing check is
part of `tests/test_hand_scripts.py`, on a fixture tree and a model of macOS's `mount` lines, not on
a Mac: what the Mac's mount table, `diskutil`, `hdiutil` and `cryptexd` print is what the first run
shows.

## The release

`release.py` (with `handlib.py` beside it, Python 3.9), run as `make release` in the product's
checkout on the Mac after `git switch --detach agent/main`: makes the tag here, builds the
candidate once, moves `main` to it, asks once, then pushes the tag with the checksum of those
files and uploads them.
The page: [doc/operate/release.md](../../doc/operate/release.md). Its landing check is
`tests/test_release_script.py`, against throwaway clones with a bare remote and a stand-in for
the build. Not tried on a Mac: the build and `uv tool run` there, and what `origin` accepts.
