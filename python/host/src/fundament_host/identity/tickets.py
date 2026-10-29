"""What the ticket sync's root pass, its user step and its session hook share: the names of
a ccache, one read of one ccache, and the decisions over two tickets.

"Freshest" is `rank`: authtime (the login behind the ticket, which renewal never moves),
then renew_till, then endtime. A write replaces a live ticket only with one that ranks
higher, renews at least as far, and lives past the next tick; it never crosses
principals.
"""

from __future__ import annotations

import errno
import hashlib
import os
import re
import stat
from dataclasses import dataclass

from ..files import atomic_write
from . import ccache

# The one settings file of the sync, its user step and its hook (decision 1): an entered
# program takes nothing from the environment.
SETTINGS_FILE = "/etc/fundament/krb-sync.json"
# A missing file switches everything off: an empty realm matches no ticket, and renewal,
# sharing and the sweep are false.
SCHEMA = {
    "realm": (str, ""),
    "min_uid": (int, 1000),
    "ccache_dir": (str, "/tmp"),
    "renew": (bool, False),
    "renew_before": (int, 7200),
    "interval": (int, 900),
    "margin": (int, 300),
    "share": (bool, False),
    "share_timeout": (int, 20),
    "sweep": (bool, False),
}
# Markers of the rate-limited logging and the hook's flag: the unit's RuntimeDirectory.
MARKER_DIR = "/run/fundament/krb-sync"
KICK_FLAG = os.path.join(MARKER_DIR, "kick")
# The share record (decision 58): per uid, the canonical ccache contents a user step with
# the share wrote, and a pending line while such a step runs. Root's StateDirectory, not
# the runtime one: a /tmp that outlives a reboot keeps its copies, and so must the record.
# The login gate refuses a ticket so recorded, so a writer of the home (the file server's
# root, a restore) never stands in for the user's password.
STATE_DIR = "/var/lib/fundament/krb-sync"
SHARE_RECORD_DIR = os.path.join(STATE_DIR, "share-sourced")
PENDING = "pending"
_DIGEST = re.compile(r"[0-9a-f]{64}")
# A record holds the current canonical's digest at most, and a pending line.
MAX_RECORD = 4096
UNIT = "fundament-krb-sync.service"

# The canonical ccache and sshd's delegated one (mkstemp's ten-character suffix), nothing
# else: a name a user chose with `kinit -c` is theirs.
CCACHE_RE = re.compile(r"krb5cc_([0-9]+)(_[A-Za-z0-9]{10})?")
DELEGATED_RE = re.compile(r"krb5cc_([0-9]+)_[A-Za-z0-9]{10}")
TMP_PREFIX = ".krb5cc_{uid}.tmp."
TMP_RE = re.compile(r"\.krb5cc_([0-9]+)\.tmp\.[A-Za-z0-9_]+")
MAX_REASON = 200  # chars of child output a log line carries

MISSING = "missing"
UNREADABLE = "unreadable"  # refused (link, foreign owner, oversized) or not a v4 ccache
OK = "ok"


def untrusted(text: str) -> str:
    """Child output as log text: printable only, one line, bounded."""
    flat = "".join(ch if ch.isprintable() else " " for ch in str(text))
    return " ".join(flat.split())[:MAX_REASON] or "no output"


def canonical_path(ccache_dir: str, uid: int) -> str:
    return os.path.join(ccache_dir, f"krb5cc_{uid}")


@dataclass(frozen=True)
class Ccache:
    """What one open of one path found. `data` is exactly the bytes parsed, so a copy of
    it is a copy of what was judged."""

    path: str
    state: str
    data: bytes = b""
    primary: str = ""
    tgt: ccache.Cred | None = None

    def holds(self, principal: str) -> bool:
        """A TGT of `principal`, in a ccache whose primary is `principal`."""
        return self.state == OK and self.primary == principal and self.tgt is not None \
            and self.tgt.client == principal


def inspect(path: str, uid: int, realm: str, *, read_owned=ccache.read_owned_bytes,
            parse=ccache.parse, lstat=os.lstat) -> Ccache:
    """Read `path` once (no link, owner `uid`) and parse those bytes. OSError other than
    "no such file" propagates: the caller tells a filesystem that failed from a file that
    is no ccache."""
    try:
        lstat(path)
    except FileNotFoundError:
        return Ccache(path, MISSING)
    try:
        data = read_owned(path, uid)
        primary, creds = parse(data)
    except ccache.CcacheError:
        return Ccache(path, UNREADABLE)
    return Ccache(path, OK, data, primary, ccache.tgt_of(creds, realm))


def rank(tgt: ccache.Cred) -> tuple:
    """Freshest first: the later login, then the later renew wall, then the later end. A
    forwarded TGT keeps the authtime and renew_till of the ticket it came from, so a
    delegated copy and its source tie until one of them is renewed."""
    return (tgt.authtime, tgt.renew_till, tgt.endtime)


def renew_due(now: float, tgt: ccache.Cred, *, renew_before: int) -> bool:
    """Less than `renew_before` of life left, still alive, renewable. An expired TGT is
    dead whatever its renew_till says: the KDC refuses a renewal that carries one."""
    if not ccache.renewable(tgt) or tgt.endtime <= now:
        return False
    return tgt.endtime - now < renew_before


def should_replace(new: ccache.Cred, old: ccache.Cred | None, now: float, *, margin: int,
                   interval: int) -> bool:
    """Whether `new` may overwrite the ccache holding `old` (None: it holds no TGT of this
    user); both are the same principal, the caller checked. `new` must live past the next
    tick, or the copy could expire before anything renews it. A dead or dying `old` has
    nothing left to protect; a live one is replaced only by a strictly fresher ticket that
    renews at least as far: a new login with a shorter renew window must never cut short a
    job the old ticket would have carried further."""
    if new.endtime <= now + margin + interval:
        return False
    if old is None or old.endtime <= now + margin:
        return True
    if new.renew_till < old.renew_till:
        return False
    return rank(new) > rank(old)


def may_write_into(dest: Ccache, principal: str) -> bool:
    """A missing canonical, an empty ccache of this user, or one holding a TGT of this
    user; never a file that does not parse or names another principal (an admin's `kinit
    admin` in the canonical ccache stays)."""
    if dest.state == MISSING:
        return True
    return dest.state == OK and dest.primary == principal and (
        dest.tgt is None or dest.tgt.client == principal)


def best_of(candidates, principal: str, now: float) -> Ccache | None:
    live = [c for c in candidates
            if c is not None and c.holds(principal) and c.tgt.endtime > now]
    return max(live, key=lambda c: rank(c.tgt)) if live else None


def discover(ccache_dir: str, min_uid: int, *, listdir=os.listdir, lstat=os.lstat):
    """uid -> the ccache paths it owns, and the (uid, path) pairs whose owner is not the
    uid in the name. krb5cc_<uid> is a promise the filesystem enforces for everyone but
    root; a mismatch is a stale rename or a reused uid, never routine."""
    by_uid: dict[int, list[str]] = {}
    skipped: list[tuple[int, str]] = []
    try:
        names = listdir(ccache_dir)
    except OSError:
        return by_uid, skipped
    for name in names:
        m = CCACHE_RE.fullmatch(name)
        if not m or int(m.group(1)) < min_uid:
            continue
        uid = int(m.group(1))
        path = os.path.join(ccache_dir, name)
        try:
            st = lstat(path)
        except OSError:
            continue
        if st.st_uid != uid:  # whatever its type: a planted FIFO or link blocks the name too
            skipped.append((uid, path))
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        by_uid.setdefault(uid, []).append(path)
    return by_uid, skipped


# Younger than this a file may still be mid-write, or its session mid-setup.
SWEEP_MIN_AGE = 300


def stale_temp_files(directory: str, pattern: re.Pattern, now: float, *, listdir=os.listdir,
                     lstat=os.lstat, min_uid: int | None = None) -> list:
    """The sync's own temp files a killed writer left, older than SWEEP_MIN_AGE. With
    `min_uid` the name carries a uid, and a file whose owner is not that uid is someone
    else's, never unlinked."""
    out = []
    try:
        names = listdir(directory)
    except OSError:
        return out
    for name in names:
        m = pattern.fullmatch(name)
        if not m or (min_uid is not None and int(m.group(1)) < min_uid):
            continue
        path = os.path.join(directory, name)
        try:
            st = lstat(path)
        except OSError:
            continue
        if min_uid is not None and st.st_uid != int(m.group(1)):
            continue
        if stat.S_ISREG(st.st_mode) and now - st.st_mtime >= SWEEP_MIN_AGE:
            out.append(path)
    return out


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def record_path(uid: int, directory: str = SHARE_RECORD_DIR) -> str:
    return os.path.join(directory, str(uid))


def read_record(uid: int, directory: str = SHARE_RECORD_DIR, *, owner: int = 0
                ) -> tuple[bool, frozenset[str]]:
    """(pending, digests) of `uid`'s share record; (False, empty) when there is none.
    ValueError for a file that is a link, not `owner`'s, readable by another, oversized or
    malformed; OSError other than "no such file" propagates. Both mean: trust nothing."""
    path = record_path(uid, directory)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        return False, frozenset()
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"{path} is a link") from None
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != owner or st.st_mode & 0o077:
            raise ValueError(f"{path}: not a regular file of uid {owner} with mode 0600")
        data = os.read(fd, MAX_RECORD + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_RECORD:
        raise ValueError(f"{path}: larger than {MAX_RECORD} bytes")
    pending, digests = False, set()
    for line in data.decode("ascii", "replace").splitlines():
        if line == PENDING:
            pending = True
        elif _DIGEST.fullmatch(line):
            digests.add(line)
        else:
            raise ValueError(f"{path}: a line that is neither {PENDING} nor a digest")
    return pending, frozenset(digests)


def write_record(uid: int, pending: bool, digests, directory: str = SHARE_RECORD_DIR) -> None:
    """Replace `uid`'s share record whole (0600, in a 0700 directory); none at all when
    there is nothing to record."""
    path = record_path(uid, directory)
    lines = ([PENDING] if pending else []) + sorted(digests)
    if not lines:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return
    os.makedirs(directory, mode=0o700, exist_ok=True)
    atomic_write(path, "".join(f"{line}\n" for line in lines), mode=0o600)
