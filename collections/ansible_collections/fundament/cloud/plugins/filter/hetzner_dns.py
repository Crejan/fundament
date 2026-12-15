"""The Hetzner zone reconcile plan (unit-tested in tests/cloud), the IONOS plan's
contract over record sets, which is what community.dns's Hetzner modules take: a declared record
list and one snapshot of the zone's record sets fold into `to_set` (record sets asserted whole
with `hetzner_dns_record_set`), `unchanged`, `to_remove` (record sets deleted whole) and
`warnings`; `report` has one line per record set the run sets or deletes, naming it and, for a set
that exists, its TTL and each value that comes or goes. The writing tasks carry the token and run
under no_log, so the role prints these lines in a task of its own.

Only the remove list takes anything away: a set by name and type, or the entry's
`values` out of it, which leaves the siblings and deletes a set left empty.

A single-valued type (A, AAAA, CNAME) is one set replaced with the declared value; a multi-valued
type (TXT, MX, CAA, SRV, NS) keeps the live siblings and adds the declared values beside them,
so a record a hand added stays until `remove` names it or its set. A TTL is the set's: the declared
one, else the default."""
from ansible.errors import AnsibleFilterError

from fundament_model.dns_values import (
    MULTI_VALUE_TYPES,
    record_fqdn,
    short,
    split_prio,
    value_key,
    withdraws,
)

PRIORITY_TYPES = ("MX", "SRV")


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
    if rtype in PRIORITY_TYPES and prio not in (None, "") and split_prio(rtype, content)[0] is None:
        return f"{int(prio)} {content}"
    return content


def _changes(rtype, live_ttl, live_values, ttl, values):
    """What differs between a live record set and the one to be: the TTL, the values that come
    and the values that go."""
    new = {value_key(rtype, v) for v in values}
    old = {value_key(rtype, v) for v in live_values}
    return ([f"ttl {live_ttl} -> {ttl}"] * (live_ttl != ttl)
            + [f"value + {short(v)}" for v in values if value_key(rtype, v) not in old]
            + [f"value - {short(v)}" for v in live_values if value_key(rtype, v) not in new])


def hetzner_dns_plan(records, live, zone, default_ttl=3600, remove=()):
    """to_set / unchanged / to_remove / warnings for one zone."""
    zone = str(zone).strip().rstrip(".")
    sets = {}
    for s in live or []:
        key = (record_fqdn(s.get("record") or s.get("prefix"), zone),
               str(s.get("type") or "").upper())
        sets[key] = {"ttl": s.get("ttl"), "value": [str(v) for v in s.get("value") or []]}
    plan = {"to_set": [], "unchanged": [], "to_remove": [], "warnings": [], "report": []}
    report = plan["report"]
    wanted = {}  # (fqdn, type) -> {"ttl", "values", "mode"}
    for entry in records or []:
        if not isinstance(entry, dict):
            raise AnsibleFilterError(
                f"hetzner_dns_plan: every record must be a mapping, got {entry!r}")
        rtype = str(entry.get("type") or "").strip().upper()
        if not rtype or entry.get("name") is None or entry.get("content") is None:
            raise AnsibleFilterError(f"hetzner_dns_plan: {entry!r} needs name, type and content")
        key = (record_fqdn(entry["name"], zone), rtype)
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
    withdrawn = {}  # (fqdn, type) -> the values that go, None: the whole set
    for entry in remove or []:
        key = (record_fqdn(entry.get("name"), zone), str(entry.get("type") or "").strip().upper())
        values = entry.get("values")
        if not values:
            withdrawn[key] = None
        elif withdrawn.get(key, []) is not None:
            withdrawn.setdefault(key, []).extend(values)
    for key, values in withdrawn.items():
        declared = wanted.get(key, {"values": []})["values"]
        if values is None and declared:
            raise AnsibleFilterError(f"hetzner_dns_plan: {key[0]} {key[1]} is declared and removed")
        for value in values or []:
            if any(withdraws(key[1], value, d) for d in declared):
                raise AnsibleFilterError(
                    f"hetzner_dns_plan: {key[0]} {key[1]} {value!r} is declared and removed")

    def kept(key, live_values):
        gone = withdrawn.get(key) or []
        return [v for v in live_values if not any(withdraws(key[1], g, v) for g in gone)]

    for (fqdn, rtype), want in wanted.items():
        current = sets.get((fqdn, rtype))
        live_values = current["value"] if current else []
        live_canon = {value_key(rtype, v) for v in live_values}
        if want["mode"] == "single":
            if len(live_values) > 1:
                plan["warnings"].append(f"{fqdn} {rtype}: {len(live_values)} live values, "
                                        "single-value mode replaces the set")
            values = want["values"]
            same = (current is not None and len(live_values) == 1
                    and live_canon == {value_key(rtype, v) for v in values})
        else:
            stay = kept((fqdn, rtype), live_values)
            missing = [v for v in want["values"] if value_key(rtype, v) not in live_canon]
            values = [*stay, *missing]
            same = current is not None and not missing and len(stay) == len(live_values)
        same = same and int(current["ttl"] or default_ttl) == want["ttl"]
        row = {"record": fqdn, "type": rtype, "ttl": want["ttl"], "value": values}
        (plan["unchanged"] if same else plan["to_set"]).append(row)
        if same:
            continue
        if current is None:
            report.append(f"add {fqdn} {rtype} ttl {want['ttl']}: "
                          + ", ".join(short(v) for v in values))
        else:
            live_ttl = int(current["ttl"] or default_ttl)
            report.append(f"update {fqdn} {rtype}: "
                          + "; ".join(_changes(rtype, live_ttl, live_values, want["ttl"], values)))
    for key, values in withdrawn.items():
        if key in wanted or key not in sets:
            continue
        stay = [] if values is None else kept(key, sets[key]["value"])
        live_ttl = int(sets[key]["ttl"] or default_ttl)
        if not stay:
            plan["to_remove"].append({"record": key[0], "type": key[1]})
            report.append(f"delete {key[0]} {key[1]}: "
                          + ", ".join(short(v) for v in sets[key]["value"]))
        elif len(stay) < len(sets[key]["value"]):
            plan["to_set"].append({"record": key[0], "type": key[1],
                                   "ttl": live_ttl, "value": stay})
            gone_values = sets[key]["value"]
            report.append(f"update {key[0]} {key[1]}: "
                          + "; ".join(_changes(key[1], live_ttl, gone_values, live_ttl, stay)))
    return plan


class FilterModule:
    def filters(self):
        return {"hetzner_dns_plan": hetzner_dns_plan}
