from __future__ import annotations

DOCUMENTATION = r"""
module: apt_sources
author: fundament
short_description: Read and convert apt source entries, and claim one repository
description:
  - Reads one-line sources files with python3-apt's C(SourceEntry) and deb822 files with
    python3-debian's round-trip parser (every URI of every stanza, Types, Suites,
    Components, Enabled) and judges each entry against C(archives), the distribution's
    own archive URIs. Without either package the module fails naming it.
  - C(state=inspect) changes nothing. It returns every entry, the pockets the enabled
    distribution entries carry, the suites it cannot name as a pocket, and each deb822
    file with a URI that is not the distribution's or a stanza without URIs (the file and
    the URI). Such a file is never removed. A field repeated in one stanza fails the
    module, since apt would read one of the two and an entry is lost either way.
  - C(state=convert) removes the distribution's entries from the one-line files (every
    other line stays as it is) and removes a deb822 file only when every URI of every
    stanza is the distribution's; otherwise it fails naming the file and the URI.
  - A path that is a link is refused.
  # A block scalar: C(Enabled: no) would end a plain one.
  - >-
    C(state=plan) and C(state=claim) serve one repository the product writes in
    C(own_file). They read C(main_list) and every C(.list) and C(.sources) file in
    C(directory) and find each enabled entry with one of C(uris) and one of C(suites).
    A file holding only such entries is removed (never C(main_list)); inside a file that
    holds others too a one-line entry is commented out and a deb822 stanza gets
    C(Enabled: no). A keyring a removed file named goes too, unless another source names
    it, a package owns it or it is ours. A matching stanza that also carries another URI
    or suite, or a match inside a link, cannot be replaced safely. With another Signed-By
    than ours the module fails naming both files, else it is kept and reported.
    C(plan) changes nothing; C(claim) applies, after the product's own file is in place.
options:
  archives:
    description: Regular expressions a whole URI (no trailing slash) must match to be the
      distribution's own archive. Required for inspect and convert.
    type: list
    elements: str
  release:
    description: The release code name the suites are read against. Required for inspect
      and convert.
    type: str
  uris:
    description: The repository's URIs (plan, claim); a trailing slash is not compared.
    type: list
    elements: str
    default: []
  suites:
    description: The repository's suites (plan, claim).
    type: list
    elements: str
    default: []
  signed_by:
    description: The keyring the product's file names (plan, claim).
    type: path
  own_file:
    description: The product's file for the repository (plan, claim); never judged.
    type: path
  directory:
    description: The sources directory (plan, claim).
    type: path
    default: /etc/apt/sources.list.d
  main_list:
    description: The main one-line file (plan, claim); edited, never removed.
    type: path
    default: /etc/apt/sources.list
  list_files:
    description: One-line sources files.
    type: list
    elements: path
    default: []
  deb822_files:
    description: deb822 sources files the distribution writes.
    type: list
    elements: path
    default: []
  own_files:
    description: deb822 files base itself rendered; read for their pockets only, so a pocket
      kept from a converted entry stays on the next run. Never judged, never removed.
    type: list
    elements: path
    default: []
  state:
    description: inspect, convert, plan or claim.
    type: str
    choices: [inspect, convert, plan, claim]
    default: inspect
"""

EXAMPLES = r"""
- name: Read the distribution's sources
  fundament.linux.apt_sources:
    archives: ['https?://deb\.debian\.org/debian']
    release: bookworm
    list_files: [/etc/apt/sources.list]
    deb822_files: [/etc/apt/sources.list.d/debian.sources]
  register: sources
"""

RETURN = r"""
entries:
  description: Every entry, {file, kind, uri, types, suites, components, enabled, ours}.
  type: list
  returned: always
pockets:
  description: The pockets (release, updates, backports, security) of the enabled
    distribution entries, deb and deb-src.
  type: list
  returned: always
unknown_suites:
  description: Suites of enabled distribution entries (deb and deb-src) that name no pocket
    of the release.
  type: list
  returned: always
foreign:
  description: Each deb822 file holding a URI that is not the distribution's, or a stanza
    without URIs, {file, uri}.
  type: list
  returned: always
deb_src:
  description: Whether an enabled distribution entry (or base's own file) carries deb-src.
  type: bool
  returned: always
removed:
  description: Files that held only the repository (plan, claim).
  type: list
  returned: plan, claim
disabled:
  description: Files in which the repository's entries are disabled (plan, claim).
  type: list
  returned: plan, claim
keyrings:
  description: Keyrings only a removed file named (plan, claim).
  type: list
  returned: plan, claim
kept:
  description: Matching entries that cannot be replaced safely but name our keyring,
    {file, uri, suite} (plan, claim).
  type: list
  returned: plan, claim
"""

# Ansible's module layout: the documentation strings come first.
import glob  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

from ansible.module_utils.basic import AnsibleModule, missing_required_lib  # noqa: E402

try:
    from debian._deb822_repro import Deb822ParagraphElement, parse_deb822_file
except ImportError:
    parse_deb822_file = None
try:
    from aptsources.sourceslist import SourceEntry
except ImportError:
    SourceEntry = None

POCKETS = {"": "release", "-updates": "updates", "-backports": "backports",
           "-security": "security"}
LIBRARIES = {"python3-debian": lambda: parse_deb822_file, "python3-apt": lambda: SourceEntry}


def deb822_entries(text):
    """Every URI of every stanza as an entry; a stanza without URIs gives one entry with
    the URI "", which is never the distribution's. The round-trip parser refuses a field
    repeated in one stanza (apt reads one of the two; an entry is lost either way); the
    plain Deb822 class would keep the last silently."""
    out = []
    for stanza in parse_deb822_file(text.splitlines(keepends=True)).iter_parts_of_type(
            Deb822ParagraphElement):
        enabled = stanza.get("Enabled", "yes").strip().lower() not in ("no", "false", "0")
        for uri in stanza.get("URIs", "").split() or [""]:
            out.append({"kind": "deb822", "uri": uri,
                        "types": stanza.get("Types", "").split(),
                        "suites": stanza.get("Suites", "").split(),
                        "components": stanza.get("Components", "").split(),
                        "enabled": enabled})
    return out


def line_entry(line):
    """The entry a one-line sources line holds, or None (a comment, a blank line, a
    commented-out entry)."""
    entry = SourceEntry(line)
    # python3-apt on a live Debian 13 node sets `invalid` on a one-line entry with a
    # `[signed-by=...]` block whose type, URI, suite and components it read correctly, so
    # the flag alone would hide a vendor installer's list. An entry is what names a type, a
    # URI and a suite; the flag decides only where those are missing.
    if entry.disabled or entry.type not in ("deb", "deb-src"):
        return None
    if entry.invalid and not (entry.uri and entry.dist):
        return None
    return {"kind": "line", "uri": entry.uri, "types": [entry.type], "suites": [entry.dist],
            "components": list(entry.comps), "enabled": True}


def ours(uri, archives):
    return any(re.fullmatch(a, uri.rstrip("/")) for a in archives)


def pocket(suite, release):
    """The pocket a suite names for the release, or None."""
    if not suite.startswith(release):
        return None
    return POCKETS.get(suite[len(release):])


def _read(path):
    if os.path.islink(path):
        raise ValueError(f"{path} is a link; base converts only the distribution's own files")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def inspect(archives, release, list_files, deb822_files, own_files=()):
    entries, foreign = [], []
    for path in own_files:
        text = _read(path)
        for entry in deb822_entries(text or ""):
            if entry["uri"] and "security" not in [pocket(x, release) for x in entry["suites"]]:
                entries.append({**entry, "file": path, "ours": True, "own": True})
    for path in list_files:
        text = _read(path)
        for line in (text or "").splitlines():
            entry = line_entry(line)
            if entry is not None:
                entries.append({**entry, "file": path, "ours": ours(entry["uri"], archives)})
    for path in deb822_files:
        text = _read(path)
        if text is None:
            continue
        for entry in deb822_entries(text):
            entry = {**entry, "file": path, "ours": ours(entry["uri"], archives)}
            entries.append(entry)
            if not entry["ours"]:
                foreign.append({"file": path, "uri": entry["uri"] or "a stanza without URIs"})
    pockets, unknown = [], []
    for entry in entries:
        # deb-src entries too: a suite only they carry is lost in the conversion as well
        if not (entry["ours"] and entry["enabled"]):
            continue
        for suite in entry["suites"]:
            found = pocket(suite, release)
            if found is None:
                if suite not in unknown:
                    unknown.append(suite)
            elif found not in pockets:
                pockets.append(found)
    deb_src = any(e["ours"] and e["enabled"] and "deb-src" in e["types"] for e in entries)
    return {"entries": entries, "pockets": pockets, "unknown_suites": unknown,
            "foreign": foreign, "deb_src": deb_src}


def converted_lines(text, archives):
    """The one-line file without the distribution's entries; every other line as it was."""
    kept = []
    for line in text.splitlines(keepends=True):
        entry = line_entry(line)
        if entry is None or not ours(entry["uri"], archives):
            kept.append(line)
    return "".join(kept)


# One repository the product writes, against every other file that carries it.
DISABLED = "# fundament: replaced by {own}: "
_OPTIONS = re.compile(r"^\s*deb(?:-src)?\s+\[([^\]]*)\]")


def _line_signed_by(line):
    found = _OPTIONS.match(line)
    for option in (found.group(1).split() if found else ()):
        key, _, value = option.partition("=")
        if key == "signed-by":
            return value
    return ""


def _stanza_signed_by(stanza):
    """A keyring path, or "" for none or an inline key block."""
    value = stanza.get("Signed-By", "").strip()
    return "" if "\n" in value else value


def _one_line_plan(path, text, match, own):
    new, matched, others, keys = [], 0, 0, []
    for line in text.splitlines(keepends=True):
        entry = line_entry(line)
        if entry is None:
            new.append(line)
        elif match(entry["uri"], entry["suites"][0]):
            matched += 1
            keys.append(_line_signed_by(line))
            new.append(DISABLED.format(own=own) + line)
        else:
            others += 1
            new.append(line)
    return matched, others, "".join(new), keys, []


def _deb822_plan(path, text, match, own, signed_by):
    parsed = parse_deb822_file(text.splitlines(keepends=True))
    stanzas = list(parsed.iter_parts_of_type(Deb822ParagraphElement))
    pure, mixed, keys = [], [], []
    for stanza in stanzas:
        if stanza.get("Enabled", "yes").strip().lower() in ("no", "false", "0"):
            continue
        pairs = [(u, x) for u in stanza.get("URIs", "").split()
                 for x in stanza.get("Suites", "").split()]
        hits = [(u, x) for u, x in pairs if match(u, x)]
        if not hits:
            continue
        if len(hits) == len(pairs):
            pure.append(stanza)
            keys.append(_stanza_signed_by(stanza))
        else:
            mixed += [{"file": path, "uri": u, "suite": x,
                       "signed_by": _stanza_signed_by(stanza)} for u, x in hits]
    others = len(stanzas) - len(pure)
    for stanza in pure:
        stanza["Enabled"] = "no"
    return len(pure), others, parsed.dump() if pure else text, keys, mixed


def plan(uris, suites, signed_by, own_file, directory, main_list, owned=lambda p: False):
    """What claiming the repository changes: removed files, disabled files with their new
    text, keyrings, kept entries; a conflict raises ValueError naming both files."""
    want = {u.rstrip("/") for u in uris}

    def match(uri, suite):
        return uri.rstrip("/") in want and suite in suites

    files = [main_list] + sorted(glob.glob(os.path.join(directory, "*.list"))
                                 + glob.glob(os.path.join(directory, "*.sources")))
    removed, disabled, keys, kept, texts = [], {}, [], [], {}
    for path in files:
        if os.path.abspath(path) == os.path.abspath(own_file) or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        texts[path] = text
        if path.endswith(".sources"):
            matched, others, new, found, mixed = _deb822_plan(path, text, match, own_file,
                                                              signed_by)
        else:
            matched, others, new, found, mixed = _one_line_plan(path, text, match, own_file)
        if os.path.islink(path) and matched:
            mixed += [{"file": path, "uri": "", "suite": "", "signed_by": ""}]
            matched = 0
        for entry in mixed:
            if entry["signed_by"] != signed_by:
                raise ValueError(
                    f"{entry['file']} names {entry['uri'] or 'the repository'} "
                    f"{entry['suite']} with Signed-By {entry['signed_by'] or 'none'} in an "
                    f"entry it cannot drop alone (a link, or a stanza with other URIs or "
                    f"suites); {own_file} signs it with {signed_by}: move that entry out")
            kept.append({k: entry[k] for k in ("file", "uri", "suite")})
        if not matched:
            continue
        if others == 0 and not mixed and path != main_list:
            removed.append(path)
            keys += found
        else:
            disabled[path] = new
    remaining = [t for p, t in texts.items() if p not in removed] + list(disabled.values())
    if os.path.exists(own_file):
        with open(own_file, encoding="utf-8") as handle:
            remaining.append(handle.read())
    keyrings = [k for k in dict.fromkeys(keys)
                if k and k != signed_by and os.path.isfile(k) and not os.path.islink(k)
                and not any(k in t for t in remaining) and not owned(k)]
    return {"removed": removed, "disabled": disabled, "keyrings": keyrings, "kept": kept,
            "before": texts}


def _claim(module, p):
    def owned(path):
        rc, _, _ = module.run_command(["dpkg-query", "-S", path])
        return rc == 0

    try:
        found = plan(p["uris"], p["suites"], p["signed_by"], p["own_file"], p["directory"],
                     p["main_list"], owned)
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        module.fail_json(msg=f"apt_sources: {exc}")
    diff = ([{"before_header": f, "after_header": f, "before": found["before"][f],
              "after": new} for f, new in found["disabled"].items()]
            + [{"before_header": f, "after_header": "(removed)",
                "before": found["before"][f], "after": ""} for f in found["removed"]])
    changed = bool(found["removed"] or found["disabled"] or found["keyrings"])
    if p["state"] == "claim" and not module.check_mode:
        for path, new in found["disabled"].items():
            temp = path + ".fundament-new"
            with open(temp, "w", encoding="utf-8") as handle:
                handle.write(new)
            module.atomic_move(temp, path)
        for path in found["removed"] + found["keyrings"]:
            os.unlink(path)
    module.exit_json(changed=changed and p["state"] == "claim", diff=diff,
                     removed=found["removed"], disabled=sorted(found["disabled"]),
                     keyrings=found["keyrings"], kept=found["kept"])


def main():
    module = AnsibleModule(argument_spec={
        "archives": {"type": "list", "elements": "str"},
        "release": {"type": "str"},
        "uris": {"type": "list", "elements": "str", "default": []},
        "suites": {"type": "list", "elements": "str", "default": []},
        "signed_by": {"type": "path"},
        "own_file": {"type": "path"},
        "directory": {"type": "path", "default": "/etc/apt/sources.list.d"},
        "main_list": {"type": "path", "default": "/etc/apt/sources.list"},
        "list_files": {"type": "list", "elements": "path", "default": []},
        "deb822_files": {"type": "list", "elements": "path", "default": []},
        "own_files": {"type": "list", "elements": "path", "default": []},
        "state": {"type": "str", "choices": ["inspect", "convert", "plan", "claim"],
                  "default": "inspect"},
    }, supports_check_mode=True, required_if=[
        ("state", "inspect", ("archives", "release")),
        ("state", "convert", ("archives", "release")),
        ("state", "plan", ("uris", "suites", "signed_by", "own_file")),
        ("state", "claim", ("uris", "suites", "signed_by", "own_file"))])
    for package, loaded in LIBRARIES.items():
        if loaded() is None:
            module.fail_json(msg=missing_required_lib(package))
    p = module.params
    if p["state"] in ("plan", "claim"):
        _claim(module, p)
        return
    try:
        found = inspect(p["archives"], p["release"], p["list_files"], p["deb822_files"],
                        p["own_files"])
    except (ValueError, OSError, UnicodeDecodeError) as exc:
        module.fail_json(msg=f"apt_sources: {exc}")
    if p["state"] == "inspect":
        module.exit_json(changed=False, **found)
    if found["foreign"]:
        first = found["foreign"][0]
        module.fail_json(msg=f"apt_sources: {first['file']} names {first['uri']}, which is not "
                         "the distribution's archive; the file is kept", **found)
    changed = []
    for path in p["list_files"]:
        text = _read(path)
        if text is None:
            continue
        new = converted_lines(text, p["archives"])
        if new != text:
            changed.append(path)
            if not module.check_mode:
                temp = path + ".fundament-new"
                with open(temp, "w", encoding="utf-8") as handle:
                    handle.write(new)
                module.atomic_move(temp, path)
    for path in p["deb822_files"]:
        if os.path.exists(path):
            changed.append(path)
            if not module.check_mode:
                os.unlink(path)
    module.exit_json(changed=bool(changed), files=changed, **found)


if __name__ == "__main__":
    main()
