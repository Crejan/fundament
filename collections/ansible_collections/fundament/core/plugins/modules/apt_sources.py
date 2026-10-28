from __future__ import annotations

DOCUMENTATION = r"""
module: apt_sources
author: fundament
short_description: Read and convert the distribution's own apt source entries
description:
  - Parses one-line sources files (C(deb) and C(deb-src), bracketed options) and deb822
    files (field names case-insensitive, continuation lines joined, every URI of every
    stanza, Types, Suites, Components, Enabled) and judges each entry against
    C(archives), the distribution's own archive URIs.
  - C(state=inspect) changes nothing. It returns every entry, the pockets the enabled
    distribution entries carry, the suites it cannot name as a pocket, and each deb822
    file with a URI that is not the distribution's or a stanza without URIs (the file and
    the URI). Such a file is never removed. A field repeated in one stanza fails the
    module: apt would read one of the two and an entry is lost either way.
  - C(state=convert) removes the distribution's entries from the one-line files (every
    other line stays as it is) and removes a deb822 file only when every URI of every
    stanza is the distribution's; otherwise it fails naming the file and the URI.
  - A path that is a link is refused.
options:
  archives:
    description: Regular expressions a whole URI (no trailing slash) must match to be the
      distribution's own archive.
    type: list
    elements: str
    required: true
  release:
    description: The release code name the suites are read against.
    type: str
    required: true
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
    description: inspect or convert.
    type: str
    choices: [inspect, convert]
    default: inspect
"""

EXAMPLES = r"""
- name: Read the distribution's sources
  fundament.core.apt_sources:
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
"""

# Ansible's module layout: the documentation strings come first.
import os  # noqa: E402
import re  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

POCKETS = {"": "release", "-updates": "updates", "-backports": "backports",
           "-security": "security"}
_OPTIONS = re.compile(r"\[[^\]]*\]")


def parse_deb822(text):
    """The stanzas of a deb822 file: lowercased field names, continuation lines joined,
    comment lines dropped."""
    stanzas, current, field = [], {}, None
    for raw in text.splitlines():
        if raw.startswith("#"):
            continue
        if not raw.strip():
            if current:
                stanzas.append(current)
            current, field = {}, None
            continue
        if raw[0] in " \t":
            if field is None:
                raise ValueError(f"a continuation line without a field: {raw.strip()!r}")
            current[field] = (current[field] + " " + raw.strip()).strip()
            continue
        name, sep, value = raw.partition(":")
        if not sep:
            raise ValueError(f"not a field: {raw!r}")
        field = name.strip().lower()
        if field in current:  # apt reads one of the two; either way an entry is lost
            raise ValueError(f"the field {name.strip()!r} repeats in one stanza")
        current[field] = value.strip()
    if current:
        stanzas.append(current)
    return stanzas


def deb822_entries(text):
    """Every URI of every stanza as an entry; a stanza without URIs gives one entry with
    the URI "", which is never the distribution's."""
    out = []
    for stanza in parse_deb822(text):
        enabled = stanza.get("enabled", "yes").lower() not in ("no", "false", "0")
        for uri in stanza.get("uris", "").split() or [""]:
            out.append({"kind": "deb822", "uri": uri,
                        "types": stanza.get("types", "").split(),
                        "suites": stanza.get("suites", "").split(),
                        "components": stanza.get("components", "").split(),
                        "enabled": enabled})
    return out


def line_entry(line):
    """The entry a one-line sources line holds, or None (a comment, a blank line)."""
    text = line.split("#", 1)[0].strip()
    if not text:
        return None
    words = _OPTIONS.sub(" ", text, count=1).split()
    if not words or words[0] not in ("deb", "deb-src") or len(words) < 3:
        return None
    return {"kind": "line", "uri": words[1], "types": [words[0]], "suites": [words[2]],
            "components": words[3:], "enabled": True}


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


def main():
    module = AnsibleModule(argument_spec={
        "archives": {"type": "list", "elements": "str", "required": True},
        "release": {"type": "str", "required": True},
        "list_files": {"type": "list", "elements": "path", "default": []},
        "deb822_files": {"type": "list", "elements": "path", "default": []},
        "own_files": {"type": "list", "elements": "path", "default": []},
        "state": {"type": "str", "choices": ["inspect", "convert"], "default": "inspect"},
    }, supports_check_mode=True)
    p = module.params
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
