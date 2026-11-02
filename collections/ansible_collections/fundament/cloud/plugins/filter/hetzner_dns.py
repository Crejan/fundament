"""home-fix-b: the Hetzner zone reconcile plan (unit-tested in tests/cloud), the IONOS plan's
contract over record sets, which is what community.dns's Hetzner modules take: a declared record
list and one snapshot of the zone's record sets fold into `to_set` (record sets asserted whole
with `hetzner_dns_record_set`), `unchanged`, `to_remove` (only what the remove list names, by
name and type) and `warnings`.

A single-valued type (A, AAAA, CNAME) is one set replaced with the declared value; a multi-valued
type (TXT, MX, CAA, SRV, NS) keeps the live siblings and adds the declared values beside them,
so a record a hand added stays until `remove` names its set. A TTL is the set's: the declared
one, else the default."""
from ansible.errors import AnsibleFilterError

MULTI_VALUE_TYPES = ("TXT", "MX", "CAA", "SRV", "NS")
HOSTNAME_TYPES = ("CNAME", "MX", "NS", "SRV", "PTR", "ALIAS")
PRIORITY_TYPES = ("MX", "SRV")


def _fqdn(name, zone):
    n = str(name if name is not None else "").strip().rstrip(".")
    if n in ("", "@", zone):
        return zone
    if n.endswith("." + zone):
        return n
    return n + "." + zone


def _canonical(rtype, value):
    c = str(value if value is not None else "").strip()
    if rtype == "TXT" and len(c) > 1 and c.startswith('"') and c.endswith('"'):
        c = c[1:-1]
    if rtype in HOSTNAME_TYPES:
        c = c.rstrip(".").lower()
    return c


def _mode_of(entry, rtype):
    mode = str(entry.get("mode") or ("multi" if rtype in MULTI_VALUE_TYPES else "single"))
    mode = mode.strip().lower()
    if mode not in ("single", "multi"):
        raise AnsibleFilterError(
            f"hetzner_dns_plan: {entry.get('name')!r} has mode {mode!r}, expected single or multi")
    return mode


def _value(entry, rtype):
    """The value as the API holds it: a priority in front of an MX or SRV value where the
    row states one apart."""
    content = str(entry.get("content"))
    prio = entry.get("prio")
    if rtype in PRIORITY_TYPES and prio not in (None, "") and not content.split()[0].isdigit():
        return f"{int(prio)} {content}"
    return content


def hetzner_dns_plan(records, live, zone, default_ttl=3600, remove=()):
    """to_set / unchanged / to_remove / warnings for one zone."""
    zone = str(zone).strip().rstrip(".")
    sets = {}
    for s in live or []:
        key = (_fqdn(s.get("record") or s.get("prefix"), zone), str(s.get("type") or "").upper())
        sets[key] = {"ttl": s.get("ttl"), "value": [str(v) for v in s.get("value") or []]}
    plan = {"to_set": [], "unchanged": [], "to_remove": [], "warnings": []}
    wanted = {}  # (fqdn, type) -> {"ttl", "values", "mode"}
    for entry in records or []:
        if not isinstance(entry, dict):
            raise AnsibleFilterError(
                f"hetzner_dns_plan: every record must be a mapping, got {entry!r}")
        rtype = str(entry.get("type") or "").strip().upper()
        if not rtype or entry.get("name") is None or entry.get("content") is None:
            raise AnsibleFilterError(f"hetzner_dns_plan: {entry!r} needs name, type and content")
        key = (_fqdn(entry["name"], zone), rtype)
        mode = _mode_of(entry, rtype)
        ttl = int(entry.get("ttl") or default_ttl)
        want = wanted.setdefault(key, {"ttl": ttl, "values": [], "mode": mode})
        if want["mode"] != mode or want["ttl"] != ttl:
            raise AnsibleFilterError(f"hetzner_dns_plan: {key[0]} {rtype} is declared with two "
                                     "modes or TTLs; a record set has one of each")
        if mode == "single" and want["values"]:
            raise AnsibleFilterError(f"hetzner_dns_plan: {key[0]} {rtype} is declared twice; a "
                                     "second value takes mode multi")
        want["values"].append(_value(entry, rtype))
    for (fqdn, rtype), want in wanted.items():
        current = sets.get((fqdn, rtype))
        live_values = current["value"] if current else []
        live_canon = {_canonical(rtype, v) for v in live_values}
        if want["mode"] == "single":
            if len(live_values) > 1:
                plan["warnings"].append(f"{fqdn} {rtype}: {len(live_values)} live values, "
                                        "single-value mode replaces the set")
            values = want["values"]
            same = (current is not None and len(live_values) == 1
                    and live_canon == {_canonical(rtype, v) for v in values})
        else:
            missing = [v for v in want["values"] if _canonical(rtype, v) not in live_canon]
            values = [*live_values, *missing]
            same = current is not None and not missing
        same = same and int(current["ttl"] or default_ttl) == want["ttl"]
        row = {"record": fqdn, "type": rtype, "ttl": want["ttl"], "value": values}
        (plan["unchanged"] if same else plan["to_set"]).append(row)
    for entry in remove or []:
        key = (_fqdn(entry.get("name"), zone), str(entry.get("type") or "").strip().upper())
        if key in wanted:
            raise AnsibleFilterError(f"hetzner_dns_plan: {key[0]} {key[1]} is declared and removed")
        if key in sets:
            plan["to_remove"].append({"record": key[0], "type": key[1]})
    return plan


class FilterModule:
    def filters(self):
        return {"hetzner_dns_plan": hetzner_dns_plan}
