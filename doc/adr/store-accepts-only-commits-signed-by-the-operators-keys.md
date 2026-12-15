---
id: store-accepts-only-commits-signed-by-the-operators-keys
title: The git-crypt store accepts, from its remote, only commits signed by a key the operator lists
date: 2026-12-15
status: proposed
---

# The git-crypt store accepts, from its remote, only commits signed by a key the operator lists

A draft for the operator to decide. Nothing in it is built.

## Context

A read of a git-crypt store takes a value only from a blob that was encrypted in the commit
([../secret-store/providers.md#what-a-read-checks](../secret-store/providers.md#what-a-read-checks)).
That closed the case of someone who may push the store's remote and has no key: they could
commit plaintext over any ref. It left the case the same page names as what no read can tell:
git-crypt binds a ciphertext to neither its path nor a time. Whoever may push the remote, and
holds any ciphertext the store ever held (the whole history is theirs to read), can commit it
at another ref, or an older ciphertext back at its own ref. It is real ciphertext under the
store's key, so every check of the read passes and `get` returns the value.

What the attacker needs: write access to the remote, which the key holders may not be the only
ones to have (the host's administrator, a taken push credential, a control host that pushes
with its own credential). What they get: not a value of their choosing, but any value the
store once held, at any ref. That is enough where a ref's meaning matters more than its
secrecy: an automation key of one host answered at the ref of another, a retired password at
the ref of a live one, a revoked credential back.

Whoever holds the key and may push can write any value; no binding helps against them. The
record is about the gap between those who may push and those who hold the key. While the
operator is the only one who can push the remotes, there is no gap. The record is to be decided
before a second person, or a control host
([control-runs-on-the-operators-mac-in-an-account-of-its-own.md](control-runs-on-the-operators-mac-in-an-account-of-its-own.md)),
pushes there.

Three facts of the code the options rest on:

- git-crypt encrypts deterministically: the same bytes at two refs are the same blob
  (the transaction relies on it to tell an unchanged put). A ciphertext is a function of its
  content only.
- The clone fast-forwards only and never merges or resets (the refresh refuses a divergence), so
  a remote cannot move a clone's history back; it can only add commits on top.
- The store runs git with its own configuration only, `commit.gpgsign=false` among it, and the
  store's own paths lie under the path rule
  ([secret-paths-lie-under-a-secrets-segment.md](secret-paths-lie-under-a-secrets-segment.md)),
  where a pusher cannot reach.

### Options

| Option | What binds | Replay at another ref | Older value at the same ref | Cost to the existing store |
|---|---|---|---|---|
| A. The ref inside the encrypted content | the value to its path | closed | open | every value rewritten once |
| B. A signed manifest of the store | each ref to the hash of its current value | closed | closed | a new file all writers contend on, a format of our own, every value listed once |
| C. Signed commits, checked against keys outside the repository | the whole tree to the one who committed it | closed | closed | one key, two settings, one anchor; no value rewritten |
| D. Detect a repeated blob in the history | nothing | partly | partly | none |
| E. Nothing built; the rule written down: push access to the remote is the key holders' | the people | closed while it holds | closed while it holds | none |

- **A.** The file holds `<ref>` and a line break before the value (a ref is a slug and holds no
  line break, so the split is exact for a binary value too); `get` refuses a blob whose first
  line is not its own ref, `put` writes it. It is cheap in code. It leaves the older value at
  its own ref: a rotation brings a new ciphertext, the old one stays valid there. To close that
  the content would need a generation that something the pusher cannot write holds, which is B
  or C. A rewrite of every value means a one-off migration; the old format's reader cannot stay
  (migration is deletion), so the operator's clone must be migrated by the release that drops
  the reader.
- **B.** The manifest lists ref and hash of the current value, and is signed (`ssh-keygen -Y`).
  A store write changes two files, and every writer contends on the one manifest, where today
  each ref is a file of its own and merges alone. It needs a format, its parser and a signature tool beside
  git, and C does the same with the signature git already makes. Dominated by C.
- **C.** Git signs a commit with an SSH key (`gpg.format=ssh`, git 2.34 and later; the store
  already requires 2.38, `gitcrypt.MIN_GIT`) and verifies it against a file of allowed signers.
  The store verifies every commit between an anchor and the commit it reads from, and a commit
  that is not signed by a listed key is refused. An unsigned commit is what a pusher without
  the signing key can produce, however real the ciphertext in it. It binds ref, value and time
  at once: a replay is a new commit, and so is a rollback, and neither is signed. It uses the
  established tool for it, and no format of ours.
- **D.** The refresh could refuse a new commit that brings a blob a ref held before, or one
  that another ref holds. Identical values at two refs are the same blob by the deterministic
  encryption, and an operator who writes from a second clone is a commit the first one did not
  make, so the check has no way to tell a legitimate write from a planted one; and a fresh
  clone sees the whole history unchecked. Rejected.
- **E.** The cost is none and the risk stays exactly where it is: a hole while a second pusher
  exists. It stays the answer until a second pusher is planned.

## Decision

Proposed, for the operator to accept or change: option C, built when a second person or a control host is about to push the store's remote,
not before. Until then option E holds: the remote is pushed by the operator only, and the
operator's hosting account is where that is enforced.

What C comes to, so that the operator can judge its size:

- One more secret, a signing key: an ed25519 key the operator generates with `ssh-keygen` on
  the Mac and keeps under the secrets directory beside the controller settings file. It is
  held as the git-crypt key is held (an unlocked file the path rule protects); no agent
  generates, prints or rotates it. A second pusher gets a key of their own, which the operator
  adds to the allowed signers.
- Two entries of the controller settings file (outside the repository, so no push changes
  them): the allowed signers file, and the anchor, the commit the signatures count from.
- The anchor is set once by the operator on the existing store, at a commit they have looked
  at, with one command that prints the tip and writes it. Commits before it are not checked, as
  today. Nothing already in the store is rewritten, and the remote needs no change.
- The store's own git configuration signs (`commit.gpgsign=true`, replacing the `false` it
  holds now) and verifies. Measured on git 2.47 in a scratch repository: a commit made with the
  key shows `G` in `git log --format=%G?`; an unsigned one `N`; one signed by a key that is not
  listed `U`, so only `G` may pass. The store's rebase, which re-creates every pending commit,
  keeps its signature only with `commit.gpgsign=true` (`rebase.gpgSign` is no git setting and
  signed nothing there); a rebase run without it would leave the operator's own commit
  unsigned and refused.
- The checks that exist stay in the first build: they guard the same surface from inside the
  commit, and a signer's own slip (an editor's copy, a mistyped ref) still needs them. Whether
  signed commits make part of them removable is a later look, with the build's code in hand.
- Verifying the range costs one `git log` per read; the build may skip it for a tip it has
  verified already.

Rotation of a slot does not have to retire the old ciphertext. Under C no one without a listed
key can bring it back, and one with the key holds every value anyway. It stays in the history
of every clone, as all of git's history does; retiring it would rewrite the remote's history,
which every clone refuses as a non-fast-forward. What a leaked key needs is another matter and
no part of this record: git-crypt has no command that re-keys a store in place (stated from its
documented behaviour, not tried here), so that case is a new store.

## Consequences

- Replay at another ref, rollback at the same ref and planting are refused by one mechanism,
  and the sentence in "What a read checks" that says what no read can tell is replaced by
  what the signature covers, when this is accepted and built.
- What C leaves: a clone made fresh from a remote that serves an old but really signed state
  takes it, because nothing it holds is newer. The operator closes that at the clone's first
  use by comparing the anchor commit they set with what they wrote last. A signer's key taken
  from the machine that holds it is a taken store.
- The operator's Mac needs the key and its settings before the first run of the release that
  builds this; a clone without them is refused with a message that names them, never a run
  that reads unchecked.
- Existing stores: a one-time hand step on the Mac (generate the key, write two settings, set
  the anchor), with complete instructions from the build. No value moves.
- Option A can still be added later for the one thing C does not give, a ref that names itself
  in its own content, but no case is known that needs it.
- Not verified: the whole flow against a real store with a remote; git on macOS (the Apple
  build) for `gpg.format=ssh` and the allowed signers file; the rebase's signing across the
  store's retry loop.

### Question for the operator

**Question:** A store value, once encrypted, can be put at any other ref by whoever may push
the remote, even without the key. Do you want the store to accept only commits signed with a
key you list?

**Options:**

1. Signed commits, built before the first second pusher (recommended, option C).
2. The rule only: the remote is pushed by you alone, nothing built (option E).
3. The ref inside the encrypted content (option A): cheaper, and an older value at its own ref
   stays open.

**Recommendation:** 1, to be built when a second person or a control host is planned. It costs
you one ssh key and a hand step of about ten minutes on the Mac; no value is rewritten.

**Consequence:** with 1, a pusher without a listed key can change nothing the store reads.
With 2, nothing changes today, and the hole is open from the day anyone besides you may push.

**What waits:** nothing today. A second person's or a control host's push access to the store
remote waits on this.
