---
id: controller-store-is-opened-daily-by-a-passphrase-of-this-machine
title: A run on the controller account opens the store by a passphrase of that machine's own, not by the recovery passphrase
date: 2026-12-07
status: proposed
---

# A run on the controller account opens the store by a passphrase of that machine's own, not by the recovery passphrase

## Context

[The control runs on the operator's Mac, in a user account of its own](control-runs-on-the-operators-mac-in-an-account-of-its-own.md)
has the store closed between runs, opened by an installed tool the operator sets, with a typed
passphrase as the way that works on any machine. The daily way meant to be a touch: an
`age-plugin-se` key of the controller account. On 2026-12-07 (macOS 27.2.1),
`age-plugin-se keygen --access-control=any-biometry` in a shell opened by `sudo -u` into that
account, made the same day, ended with `Authentication failure`.

What is known, and from where:

- The plugin makes a CryptoKit Secure Enclave key, usable while unlocked, with the `biometryAny`
  constraint, and prints Apple's error as it gets it (its `Sources/Plugin.swift` and
  `Sources/Crypto.swift`, version 0.3.0, <https://github.com/remko/age-plugin-se>).
- Apple: `biometryAny` needs Touch ID "enrolled with at least one finger"
  (<https://developer.apple.com/documentation/security/secaccesscontrolcreateflags/biometryany>).
  Fingerprints are enrolled per account, by that account logged in
  (<https://support.apple.com/guide/mac-help/use-touch-id-mchl16fbf90a/mac>).
- Apple: the data protection keychain, which Secure Enclave protection of a key belongs to, "is
  only available in a user login context"
  (<https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains>), and a
  process's user id is only one part of its context
  (<https://developer.apple.com/library/archive/technotes/tn2083/_index.html>, an old note).
  Neither page speaks of CryptoKit or of `sudo -u`.

Not known: which of these refused. No fingerprint of the account is recorded, the shell was started
from the operator's login session and not from one of the controller's, and the controller had, as far
as recorded, never logged in. Whether any of the three, once mended, lets a run started from the
operator's account ask for a touch is not documented in what was read.

Without a daily way of its own, a run asks for the passphrase of `key.passphrase.age`. That
passphrase is then typed at every run into a terminal of the operator's account, which can read
it, and with a clone of the store's remote it opens the store on any machine, for good.

## Decision

- **Two passphrases, two jobs.** The store's key is wrapped a second time under a passphrase into
  a file in the controller account's home, below `secrets/`, never committed and never copied to
  another machine. The settings' `unlock` is `age -d` of that file. The passphrase of
  `key.passphrase.age` stays for a new or a lost machine and for a lost local file, and is not
  typed on a working controller.
- **The operator makes it**, in the controller account, and keeps its passphrase where they keep
  their own passwords. `age` may make it, or the operator chooses it: the file does not leave the
  account.
- **No product mechanism is added**: `unlock` is an argv whose terminal is the operator's, and
  `age` asks on the terminal.
- **A touch is not given up and not built.** It is taken up again if a probe on the Mac shows
  that a run started as the accepted record says can use a Secure Enclave key of the controller
  account. Until then the product's pages and scripts promise no touch.

## Consequences

- A run costs sudo's own check and one typed passphrase, once per command that opens the store.
- A taken session of the operator's own account can read the typed passphrase. It opens nothing
  without the file, which takes root on the machine or the controller account.
- A taken session of the controller account reads the file and waits for the next typing, as with
  any way that ends in an open store during a run.
- Whoever gets the controller's home as files (an unencrypted disk, a backup of the home) can
  guess offline against the local file. The store's directory, this file with it, stays out of
  backups.
- A wrong local passphrase leads to the product's line that the unlock command failed and to a
  second prompt, which wants the other passphrase; Ctrl-C and again is the cheap way.
- `store_closing.py` must be able to add this to a store that already has `key.passphrase.age`,
  open or closed, without making that file again, and to leave the store closed.
- Rejected, the recovery passphrase as the daily way: it hands the operator's account a secret
  that works without the machine.
- Rejected, a touch in the operator's account that releases the store's key to the run: that
  account then holds the key.
- Rejected, the same releasing only a second half, the other half in the controller's home: it
  holds the line of the accepted record about as well as this one and costs a touch instead of
  typing, but it puts part of the opening into the operator's account, which that record keeps
  free of it, and needs the product to pass the half into a run; on standard input it would take
  what `fundament ssh` needs.
- Rejected, no prompt of the store's own, with sudo's check alone: the key then lies readable to
  the controller account between runs, and the store is closed in name only.
- Not bought and not tried: a hardware token with an `age` plugin.
- Not verified on a Mac: `age`'s prompt through `sudo -u` inside a run of `fundament`.
