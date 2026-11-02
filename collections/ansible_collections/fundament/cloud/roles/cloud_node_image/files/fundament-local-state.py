#!/usr/bin/python3 -I
"""PAM session hook: the per-user scratch tree under /var/tmp/<user>.

/var/tmp is 1777, so any user can create <victim> before the victim's first
login, and the stock 30-day sweep reopens that window on an idle account. The
hook therefore never trusts an entry it did not create: anything of the wrong
type, owner or mode is renamed into a root-only quarantine and logged, and
every directory is created and opened through a dir_fd with O_NOFOLLOW so no
component can be redirected by a symlink. The quarantine is outside /var/tmp
because a rename target inside it can be blocked by a planted file.

Run from `pam_exec` on every session. `--base-only` creates just /var/tmp/<user>, for hosts
that do not redirect caches into it.

Deliberately NOT on the host kit: the distribution's interpreter, the standard
library and nothing else. pam_env points PYTHONUSERBASE, CARGO_HOME, the npm
cache and the VS Code server at this tree whether or not the hook ran, so a
hook that silently does not run leaves a 1777 directory any user can plant
for the next one. /usr/bin/python3 is there whenever the host boots; an
environment under the kit's prefix is one more thing that can be absent.
"""

import errno
import os
import pwd
import stat
import sys
import syslog

BASE_DIR = "/var/tmp"
QUARANTINE_DIR = "/var/lib/fundament-local-state/stale"
MODE = 0o700
# O_NONBLOCK: a planted FIFO must fail, never park root's open at login.
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK
MIN_UID = 1000   # below this the account is the system's, not a person's
QUARANTINE_UID = 0   # the hook runs as root; a quarantine owned by anyone else is not ours
ATTEMPTS = 5     # a planted entry can be re-planted between validate and mkdir

# The tree a site's session environment points XDG_CACHE_HOME, CARGO_HOME, GOPATH,
# GOCACHE, PYTHONUSERBASE, npm_config_cache and VSCODE_AGENT_FOLDER at.
SUBDIRS = [
    "cache",
    "cache/npm",
    "cache/go-build",
    "state",
    "cargo",
    "go",
    "python",
    "vscode-server",
    "vscode-userdata",
    "vscode-userdata/Cache",
    "vscode-userdata/CachedData",
    "vscode-userdata/CodeCache",
    "vscode-userdata/GPUCache",
    "vscode-userdata/logs",
    "vscode-userdata/workspaceStorage",
]


class Unsafe(OSError):
    """The path could not be made safe within ATTEMPTS."""


def log(message, priority=syslog.LOG_WARNING):
    syslog.syslog(syslog.LOG_AUTH | priority, "fundament-local-state: " + message)


def quarantine_fd():
    """dir_fd of the root-only quarantine, or None if it is not trustworthy.

    /var/lib is root-owned, so this is belt to the sticky parent's braces: both
    levels are created 0700 explicitly, and the result is verified on the open
    descriptor before anything is renamed into it.
    """
    parent = os.path.dirname(QUARANTINE_DIR)
    for path in (parent, QUARANTINE_DIR):
        try:
            os.mkdir(path, MODE)
        except FileExistsError:
            pass
        except OSError:
            return None

    try:
        fd = os.open(QUARANTINE_DIR, DIR_FLAGS)
    except OSError:
        return None

    st = os.fstat(fd)
    if st.st_uid != QUARANTINE_UID or (st.st_mode & 0o077):
        os.close(fd)
        log(f"{QUARANTINE_DIR} is not root-only, quarantining in place instead",
            syslog.LOG_CRIT)
        return None
    return fd


def quarantine(parent_fd, name, user, reason):
    """Rename a hostile entry aside; root may rename despite the sticky bit.

    The name is unguessable and the destination is root-only, so neither the
    target nor the source directory can be pre-blocked. A quarantine on a
    separate filesystem falls back to the sticky parent, where the random name
    is what keeps the rename from being blocked.
    """
    stale = f".stale-{user}-{os.urandom(8).hex()}"
    dest_fd = quarantine_fd()
    try:
        if dest_fd is None:
            os.rename(name, stale, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
        else:
            try:
                os.rename(name, stale, src_dir_fd=parent_fd, dst_dir_fd=dest_fd)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                os.rename(name, stale, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
    finally:
        if dest_fd is not None:
            os.close(dest_fd)
    log(f"{name} renamed to {stale} ({reason})")


def ensure_dir(parent_fd, name, user, uid, gid):
    """Create or validate one component below parent_fd; return its dir_fd.

    Ownership is only ever written to a directory this call created: chown-ing
    a path someone else planted is how the hole gets handed over. The mode is
    tightened on a directory the user made themselves, which is safe because
    the owner is verified on the open file descriptor first.
    """
    for _ in range(ATTEMPTS):
        created = True
        try:
            os.mkdir(name, MODE, dir_fd=parent_fd)
        except FileExistsError:
            created = False

        try:
            fd = os.open(name, DIR_FLAGS, dir_fd=parent_fd)
        except OSError as exc:
            # Only the two errnos that mean "this is not a directory of ours".
            # Quarantining on a transient EIO would delete a healthy tree.
            if exc.errno not in (errno.ELOOP, errno.ENOTDIR):
                raise
            quarantine(parent_fd, name, user, f"not a directory: {exc}")
            continue

        st = os.fstat(fd)
        if created:
            os.fchown(fd, uid, gid)
            os.fchmod(fd, MODE)
            return fd

        if st.st_uid != uid or (st.st_mode & 0o022):
            os.close(fd)
            quarantine(parent_fd, name, user,
                       f"uid {st.st_uid} mode {stat.S_IMODE(st.st_mode):04o}, expected uid "
                       f"{uid} and no group/other write")
            continue

        if stat.S_IMODE(st.st_mode) != MODE:
            os.fchmod(fd, MODE)
        return fd

    log(f"{name} could not be secured in {ATTEMPTS} attempts", syslog.LOG_CRIT)
    raise Unsafe(errno.EAGAIN, "quarantine loop exhausted", name)


def main(argv):
    user = os.environ.get("PAM_USER", "")
    if not user:
        return 0

    if "/" in user or user in (".", ".."):
        log(f"refusing the user name {user!r}", syslog.LOG_CRIT)
        return 1

    try:
        entry = pwd.getpwnam(user)
    except KeyError:
        return 0

    if entry.pw_uid < MIN_UID:
        return 0

    base_only = "--base-only" in argv
    fds = []
    try:
        root_fd = os.open(BASE_DIR, DIR_FLAGS)
        fds.append(root_fd)
        base_fd = ensure_dir(root_fd, user, user, entry.pw_uid, entry.pw_gid)
        fds.append(base_fd)

        if base_only:
            return 0

        opened = {"": base_fd}
        for path in SUBDIRS:
            parent, _, name = path.rpartition("/")
            fd = ensure_dir(opened[parent], name, user, entry.pw_uid, entry.pw_gid)
            opened[path] = fd
            fds.append(fd)
    except OSError as exc:
        log(f"{BASE_DIR}/{user} not usable: {exc}")
        return 1
    finally:
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
