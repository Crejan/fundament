"""IONOS zone reconcile plan (unit-tested in tests/core).

Folds a declared record list and a snapshot of the zone's live records into
to_add / to_change / unchanged buckets. A live record that no declaration names
lands in none of them: only a record the remove list names is ever deleted, into
to_remove, with its id, name, type and content: every value at that name and type, or only the
entry's `values`.

`report` has one line per record the run adds, updates or deletes, naming it and, for an update,
each field that differs with the live and the declared value. The writing tasks carry the token
and run under no_log, so the role prints these lines in a task of its own. A long content is
shortened; a content that differs only in quoting or splitting is the same value and no change.

The buckets are not called `update`: Jinja resolves `plan.update` to the dict
method, not the key, and the loop over it then silently iterates nothing.

Matching depends on the type. A second value at one name is a misconfiguration
for A/AAAA/CNAME, so those match on (name, type) and are updated in place. For
TXT/MX/CAA/SRV/NS several values at one name are ordinary DNS, so those match on
(name, type, content) and a missing content is added beside its siblings.

IONOS's API documents a TXT `content` as a string and says nothing of quoting or
of the 255 octets one DNS string holds. So a value read bare, quoted whole or as
several quoted strings compares as the same value. A value over 255 octets is
sent as quoted strings, the zone file's form, in which the API's CAA example
quotes; a shorter one is sent verbatim.
"""
from ansible.errors import AnsibleFilterError
from ansible_collections.community.dns.plugins.filter.txt import quote_txt, unquote_txt
from ansible_collections.community.dns.plugins.module_utils.conversion.base import (
    DNSConversionError,
)

from fundament_model.dns_values import (
    MULTI_VALUE_TYPES,
    record_fqdn,
    short,
    split_prio,
    value_key,
    withdraws,
)


def _joined(content):
    """A TXT value out of its quoted form, however many strings it is; what is no
    quoted form stays as it is, so bare spaces are kept."""
    if not (len(content) > 1 and content[0] == content[-1] == '"'):
        return content
    try:
        return unquote_txt(content)
    except DNSConversionError:  # a quote inside that is data: only the outer pair is spelling
        return content[1:-1]


def _canonical(rtype, content):
    """Content in the form the two sides are comparable in."""
    return value_key(rtype, content, unquote=_joined)[1]


def _wire(rtype, content):
    """Content as it is submitted."""
    if rtype != "TXT":
        return content
    plain = _canonical(rtype, content)
    return quote_txt(plain, always_quote=True) if len(plain.encode()) > 255 else content


def _mode_of(entry, rtype):
    mode = entry.get("mode") or ("multi" if rtype in MULTI_VALUE_TYPES else "single")
    mode = str(mode).strip().lower()
    if mode not in ("single", "multi"):
        raise AnsibleFilterError(
            f"ionos_dns_plan: {entry.get('name')!r} has mode {mode!r}, expected single or multi"
        )
    return mode


def _as_int(value, default=0):
    return default if value in (None, "") else int(value)


def _differs(current, desired, rtype, want):
    """The fields of a live record that are not what is declared, each with both values."""
    pairs = [
        ("content", _canonical(rtype, current.get("content")) != want,
         short(current.get("content")), short(desired["content"])),
        ("ttl", _as_int(current.get("ttl")) != desired["ttl"],
         _as_int(current.get("ttl")), desired["ttl"]),
        ("prio", _as_int(current.get("prio")) != desired["prio"],
         _as_int(current.get("prio")), desired["prio"]),
        ("disabled", bool(current.get("disabled")), True, False),
    ]
    return [{"field": f, "live": live, "declared": declared}
            for f, differs, live, declared in pairs if differs]


def _report(plan):
    """One line per record the run changes."""
    def shown(row):
        prio = f" prio {row['prio']}" if row.get("prio") else ""
        return f"{row['name']} {row['type']} {short(row['content'])}{prio}"

    lines = [f"add {shown(r)} ttl {r['ttl']}" for r in plan["to_add"]]
    for r in plan["to_change"]:
        fields = ", ".join(f"{d['field']} {d['live']} -> {d['declared']}" for d in r["differs"])
        lines.append(f"update {r['name']} {r['type']}: {fields}")
    lines += [f"delete {shown(r)}" for r in plan["to_remove"]]
    return lines


def ionos_dns_plan(records, live, zone, default_ttl=3600, remove=()):
    """to_add / to_change / unchanged / to_remove / warnings for one zone."""
    zone = str(zone).strip().rstrip(".")
    live = list(live or [])
    plan = {"to_add": [], "to_change": [], "unchanged": [], "to_remove": [], "warnings": [],
            "report": []}
    seen = set()
    declared = []

    for entry in records or []:
        if not isinstance(entry, dict):
            raise AnsibleFilterError(
                f"ionos_dns_plan: every record must be a mapping, got {entry!r}")
        rtype = str(entry.get("type") or "").strip().upper()
        name, content = entry.get("name"), entry.get("content")
        if not rtype or name is None or content is None:
            raise AnsibleFilterError(f"ionos_dns_plan: {entry!r} needs name, type and content")

        fqdn = record_fqdn(name, zone)
        ttl = _as_int(entry.get("ttl"), int(default_ttl))
        prio = _as_int(entry.get("prio"))
        # IONOS holds an MX or SRV priority apart from the content.
        own_prio, content = split_prio(rtype, str(content))
        prio = prio if own_prio is None else own_prio
        mode = _mode_of(entry, rtype)
        want = _canonical(rtype, content)

        key = (fqdn, rtype, want) if mode == "multi" else (fqdn, rtype)
        if key in seen:
            raise AnsibleFilterError(f"ionos_dns_plan: {fqdn} {rtype} is declared twice")
        seen.add(key)
        declared.append((fqdn, rtype, mode, want, {
            "name": fqdn, "type": rtype, "content": _wire(rtype, content),
            "ttl": ttl, "prio": prio, "disabled": False}))

    def at(fqdn, rtype):
        return [r for r in live if record_fqdn(r.get("name"), zone) == fqdn
                and str(r.get("type") or "").strip().upper() == rtype]

    gone = {}  # id -> the live record to delete, each once
    for entry in remove or []:
        fqdn = record_fqdn(entry.get("name"), zone)
        rtype = str(entry.get("type") or "").strip().upper()
        values = entry.get("values")
        stated = [d for f, t, _, _, d in declared if (f, t) == (fqdn, rtype)]
        if not values:
            if stated:
                raise AnsibleFilterError(f"ionos_dns_plan: {fqdn} {rtype} is declared and removed")
            gone.update((r["id"], r) for r in at(fqdn, rtype))
            continue
        for value in values:
            if any(withdraws(rtype, value, d["content"], d["prio"], _joined) for d in stated):
                raise AnsibleFilterError(
                    f"ionos_dns_plan: {fqdn} {rtype} {value!r} is declared and removed")
            gone.update((r["id"], r) for r in at(fqdn, rtype)
                        if withdraws(rtype, value, r.get("content"), r.get("prio"), _joined))
    plan["to_remove"] = [
        {"id": r["id"], "name": record_fqdn(r.get("name"), zone),
         "type": str(r.get("type") or "").strip().upper(), "content": r.get("content"),
         "prio": _as_int(r.get("prio"))} for r in gone.values()]

    for fqdn, rtype, mode, want, desired in declared:
        # A record that goes is no record to update in place.
        at_name = [r for r in at(fqdn, rtype) if r.get("id") not in gone]
        if mode == "multi":
            matches = [r for r in at_name if _canonical(rtype, r.get("content")) == want]
        else:
            matches = at_name
            if len(at_name) > 1:
                plan["warnings"].append(
                    f"{fqdn} {rtype}: {len(at_name)} live records, single-value mode updates "
                    "the first"
                )

        if not matches:
            plan["to_add"].append(desired)
            continue

        current = matches[0]
        unchanged = (_canonical(rtype, current.get("content")) == want
                     and _as_int(current.get("ttl")) == desired["ttl"]
                     and _as_int(current.get("prio")) == desired["prio"]
                     and not current.get("disabled"))
        if unchanged:
            plan["unchanged"].append(desired)
        else:
            plan["to_change"].append({
                "id": current.get("id"),
                "name": fqdn,
                "type": rtype,
                "content": desired["content"],
                "ttl": desired["ttl"],
                "body": {k: desired[k] for k in ("disabled", "content", "ttl", "prio")},
                "differs": _differs(current, desired, rtype, want),
            })
    plan["report"] = _report(plan)
    return plan


class FilterModule:
    def filters(self):
        return {"ionos_dns_plan": ionos_dns_plan}
