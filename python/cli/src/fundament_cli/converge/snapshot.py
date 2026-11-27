"""The run's snapshot of the checked commit (decision 46, ruling 4): every reader of the run
reads the site from here, never from the worktree.

The site subtree of the pinned commit is written from raw blobs (`ls-tree` plus `cat-file
--batch`, no attribute consulted, replace objects off), each blob's hash checked against its
id, into `<run>/site/<the site's path in its checkout>`, read-only, with the directories the
site reads beside it (shared roles, its origin site) at their own paths and a `.git`
directory marking `<run>/site` as the checkout's top (`export_site`, fix-3): the loader
resolves `site_roles` and `origin` in the snapshot as it did in the checkout, bounded by that
marker. Objects are immutable by
id, so once written the snapshot is the commit: an edit, a commit or an ignored file in the
worktree after the check never reaches a reader. `git archive` is not used: it applies the
eol, ident and working-tree-encoding conversions and `export-subst`.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .boundary import HEX, Shared, _git, _Hung
from .errors import Refused

SNAPSHOT_DIR = "site"
_FILE_MODES = ("100644", "100755")
_HASHES = {"sha1": hashlib.sha1, "sha256": hashlib.sha256}


def _refused(problem: str) -> Refused:
    return Refused(f"the snapshot of the site commit: {problem}; nothing of the run reads "
                   "the worktree")


def _parts(path: str) -> list[str]:
    """The path's components, refused if one could leave or shadow the snapshot."""
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", "..") or part.lower() == ".git":
            raise _refused(f"{path!r} has the component {part!r}")
    if "\\" in path or any(ord(c) < 32 or ord(c) == 127 for c in path):
        raise _refused(f"{path!r} holds a backslash or a control character")
    return parts


def _listing(top: str, prefix: str, commit: str) -> list[tuple[str, str, str]]:
    """(mode, id, path) of every entry under the site directory of `commit`."""
    r = _git(top, "ls-tree", "-r", "-z", "--full-tree", f"{commit}:{prefix}")
    if r.returncode != 0:
        raise _refused(f"git ls-tree failed: {r.stderr.strip()}")
    out = []
    for entry in (e for e in r.stdout.split("\0") if e):
        meta, _, path = entry.partition("\t")
        mode, kind, oid = meta.split(" ")
        if mode not in _FILE_MODES or kind != "blob":
            what = "a link" if mode == "120000" else "a submodule" if mode == "160000" \
                else f"mode {mode}"
            raise _refused(f"{prefix}{path} is {what}; a site holds plain files only")
        if not HEX.fullmatch(oid):
            raise _refused(f"{path}: git named the object {oid!r}")
        out.append((mode, oid, path))
    return out


def _blobs(top: str, ids: list[str], algorithm: str) -> dict[str, bytes]:
    """Each id's raw bytes, verified against the id."""
    if not ids:
        return {}
    r = _git(top, "cat-file", "--batch", stdin="".join(f"{i}\n" for i in ids).encode(),
             text=False)
    if r.returncode != 0:
        raise _refused(f"git cat-file failed: {r.stderr.strip()}")
    data, pos, out = r.stdout, 0, {}
    for oid in ids:
        end = data.find(b"\n", pos)
        if end < 0:
            raise _refused(f"git cat-file ended before {oid}")
        header = data[pos:end].decode(errors="replace").split(" ")
        if len(header) != 3 or header[0] != oid or header[1] != "blob":
            raise _refused(f"git cat-file answered {' '.join(header)!r} for {oid}")
        size = int(header[2])
        blob = data[end + 1:end + 1 + size]
        if len(blob) != size or data[end + 1 + size:end + 2 + size] != b"\n":
            raise _refused(f"git cat-file cut {oid} short")
        pos = end + 2 + size
        if _HASHES[algorithm](b"blob %d\0" % size + blob).hexdigest() != oid:
            raise _refused(f"the object {oid} does not hash to its id (a corrupt object)")
        out[oid] = blob
    return out


def export(top: str, prefix: str, commit: str, dest: Path) -> Path:
    """Write the site directory of `commit` (`prefix` inside the checkout at `top`) into
    `dest`, which must not exist; files 0400, directories 0500 at the end."""
    if not HEX.fullmatch(commit):
        raise _refused(f"{commit!r} is no commit id")
    try:
        r = _git(top, "rev-parse", "--show-object-format")
        algorithm = r.stdout.strip() if r.returncode == 0 else ""
        if algorithm not in _HASHES:
            raise _refused(f"git names the object format {algorithm!r}")
        entries = _listing(top, prefix, commit)
        blobs = _blobs(top, sorted({oid for _, oid, _ in entries}), algorithm)
    except _Hung as exc:
        raise _refused(str(exc)) from None
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest.mkdir(mode=0o700)
    made, known = [dest], {dest}
    for _mode, oid, path in entries:
        parts = _parts(path)
        folder = dest
        for part in parts[:-1]:
            folder = folder / part
            if folder not in known:
                try:
                    folder.mkdir(mode=0o700)
                except FileExistsError:
                    raise _refused(f"{path} collides with another path of the commit on "
                                   "this filesystem (case or Unicode normalisation)") from None
                made.append(folder)
                known.add(folder)
        try:
            fd = os.open(folder / parts[-1],
                         os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o400)
        except FileExistsError:
            raise _refused(f"{path} collides with another path of the commit on this "
                           "filesystem (case or Unicode normalisation)") from None
        with os.fdopen(fd, "wb") as handle:
            handle.write(blobs[oid])
    for folder in reversed(made):
        os.chmod(folder, 0o500)
    return dest


def export_site(top: str, prefix: str, shared: Shared | None, commit: str, root: Path,
                name: str) -> Path:
    """The run's snapshot under `root` (`<run>/site`): the site directory at `prefix` of
    `commit` (at `root/<name>` when the site is the checkout's top), each directory of
    `shared` beside it, and the top marker. Returns the site's directory."""
    site = export(top, prefix, commit, root / (prefix.strip("/") or name))
    for other in (shared or Shared()).prefixes:
        export(top, other, commit, root / other.strip("/"))
    # The loader bounds `site_roles` and `origin` by the nearest .git above the site
    # (`site_roles.repository_of`); here that is the snapshot's top, as in the checkout.
    (root / ".git").mkdir(mode=0o500)
    return site
