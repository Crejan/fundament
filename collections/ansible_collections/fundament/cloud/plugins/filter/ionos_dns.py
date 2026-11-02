"""IONOS zone reconcile plan (unit-tested in tests/core).

Folds a declared record list and a snapshot of the zone's live records into
to_add / to_change / unchanged buckets. A live record that no declaration names
lands in none of them: only a record the remove list names is ever deleted, into
to_remove, by its id, every value at that name and type.

The buckets are not called `update`: Jinja resolves `plan.update` to the dict
method, not the key, and the loop over it then silently iterates nothing.

Matching depends on the type. A second value at one name is a misconfiguration
for A/AAAA/CNAME, so those match on (name, type) and are updated in place. For
TXT/MX/CAA/SRV/NS several values at one name are ordinary DNS, so those match on
(name, type, content) and a missing content is added beside its siblings.
"""
from ansible.errors import AnsibleFilterError

# Types where several values at one name are DNS, not drift.
MULTI_VALUE_TYPES = ("TXT", "MX", "CAA", "SRV", "NS")
# Types whose content is a host name, where case and a trailing dot are not data.
HOSTNAME_TYPES = ("CNAME", "MX", "NS", "SRV", "PTR", "ALIAS")


def _fqdn(name, zone):
    """Zone-file naming: `@`, the bare zone and a relative label all resolve."""
    n = str(name if name is not None else "").strip().rstrip(".")
    if n in ("", "@", zone):
        return zone
    if n.endswith("." + zone):
        return n
    return n + "." + zone


def _canonical(rtype, content):
    """Content in the form the two sides are comparable in.

    TXT loses one pair of surrounding double quotes, because whether the API
    stores a TXT value quoted is not established and a hand-created record may
    carry them either way; submitting stays verbatim, only matching normalises.
    """
    c = str(content if content is not None else "").strip()
    if rtype == "TXT" and len(c) > 1 and c.startswith('"') and c.endswith('"'):
        c = c[1:-1]
    if rtype in HOSTNAME_TYPES:
        c = c.rstrip(".").lower()
    return c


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


def ionos_dns_plan(records, live, zone, default_ttl=3600, remove=()):
    """to_add / to_change / unchanged / to_remove / warnings for one zone."""
    zone = str(zone).strip().rstrip(".")
    live = list(live or [])
    plan = {"to_add": [], "to_change": [], "unchanged": [], "to_remove": [], "warnings": []}
    seen = set()

    for entry in records or []:
        if not isinstance(entry, dict):
            raise AnsibleFilterError(
                f"ionos_dns_plan: every record must be a mapping, got {entry!r}")
        rtype = str(entry.get("type") or "").strip().upper()
        name, content = entry.get("name"), entry.get("content")
        if not rtype or name is None or content is None:
            raise AnsibleFilterError(f"ionos_dns_plan: {entry!r} needs name, type and content")

        fqdn = _fqdn(name, zone)
        ttl = _as_int(entry.get("ttl"), int(default_ttl))
        prio = _as_int(entry.get("prio"))
        mode = _mode_of(entry, rtype)
        want = _canonical(rtype, content)

        key = (fqdn, rtype, want) if mode == "multi" else (fqdn, rtype)
        if key in seen:
            raise AnsibleFilterError(f"ionos_dns_plan: {fqdn} {rtype} is declared twice")
        seen.add(key)

        at_name = [r for r in live
                   if _fqdn(r.get("name"), zone) == fqdn
                   and str(r.get("type") or "").strip().upper() == rtype]
        if mode == "multi":
            matches = [r for r in at_name if _canonical(rtype, r.get("content")) == want]
        else:
            matches = at_name
            if len(at_name) > 1:
                plan["warnings"].append(
                    f"{fqdn} {rtype}: {len(at_name)} live records, single-value mode updates "
                    "the first"
                )

        desired = {"name": fqdn, "type": rtype, "content": str(content),
                   "ttl": ttl, "prio": prio, "disabled": False}
        if not matches:
            plan["to_add"].append(desired)
            continue

        current = matches[0]
        unchanged = (_canonical(rtype, current.get("content")) == want
                     and _as_int(current.get("ttl")) == ttl
                     and _as_int(current.get("prio")) == prio
                     and not current.get("disabled"))
        if unchanged:
            plan["unchanged"].append(desired)
        else:
            plan["to_change"].append({
                "id": current.get("id"),
                "name": fqdn,
                "type": rtype,
                "content": str(content),
                "ttl": ttl,
                "body": {"disabled": False, "content": str(content), "ttl": ttl, "prio": prio},
            })
    for entry in remove or []:
        fqdn = _fqdn(entry.get("name"), zone)
        rtype = str(entry.get("type") or "").strip().upper()
        if any((fqdn, rtype) == k[:2] for k in seen):
            raise AnsibleFilterError(f"ionos_dns_plan: {fqdn} {rtype} is declared and removed")
        plan["to_remove"] += [r["id"] for r in live if _fqdn(r.get("name"), zone) == fqdn
                              and str(r.get("type") or "").strip().upper() == rtype]
    return plan


class FilterModule:
    def filters(self):
        return {"ionos_dns_plan": ionos_dns_plan}
