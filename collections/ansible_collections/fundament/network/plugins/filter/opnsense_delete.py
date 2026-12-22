"""What a converge may delete from the appliance: marked filter rules and aliases the model no
longer derives.

One pure function computes the set, so a dry run and the write run that confirms it compute the
same one. Nothing is deleted that the check did not show: the write run is given the digest of
the set the check printed and refuses where its own differs. The set is only ever made of items
that carry the run's tag in their description. The seed's admin rules, the firmware's own rules
and every hand-made item are unmarked, and a legacy or automatic rule is no item of the model.
"""

import hashlib
import ipaddress
import json
import re

from ansible.errors import AnsibleFilterError

AREAS = ("rule", "alias")

# The fields of a row that name an alias (an address, a port, a NAT target); a name in one of
# them is a use.
_REFERENCES = ("source_net", "source_port", "destination_net", "destination_port",
               "source.network", "source.port", "destination.network", "destination.port",
               "target", "local-port", "target_port")

_BOX = ("(self)", "self")
_TCP = ("", "any", "tcp", "tcp/udp")


def _tokens(value):
    return [t for t in re.split(r"[,\s]+", str(value or "")) if t]


def _marked(row, tag):
    description = str(row.get("description") or "")
    return description == tag or description.startswith(tag + " ")


def _flag(value):
    return str(value).strip().lower() in ("1", "true", "yes")


def _leaves(token, content, seen=()):
    """The tokens an alias name stands for, down to what is no alias."""
    if token not in content or token in seen:
        return [token]
    return [leaf for inner in _tokens(content[token])
            for leaf in _leaves(inner, content, seen + (token,))]


def _covers_port(leaf, ports):
    if leaf.isdigit():
        return int(leaf) in ports
    low, sep, high = leaf.replace(":", "-").partition("-")
    return bool(sep) and low.isdigit() and high.isdigit() and any(
        int(low) <= port <= int(high) for port in ports)


def _is_way_in(row, way_in, content):
    """Whether a pass rule is one the converge's own session may arrive through: inbound, TCP,
    its destination the box itself (the box's own name, one of its addresses, an alias of
    them) or any, its port one the box answers on. A rule without a port reaches the box only
    where the destination names the box; to `any` it is an ordinary rule to the internet."""
    if str(row.get("action") or "pass").lower() != "pass":
        return False
    if str(row.get("direction") or "in").lower() == "out":
        return False
    if str(row.get("protocol") or "").lower() not in _TCP:
        return False
    own = [ipaddress.ip_address(a) for a in way_in.get("addresses") or []]
    ports = {int(p) for p in way_in.get("ports") or []}
    box = anywhere = False
    for token in _tokens(row.get("destination_net")) or ["any"]:
        for leaf in _leaves(token, content):
            if leaf.lower() in _BOX:
                box = True
            elif leaf.lower() == "any":
                anywhere = True
            else:
                try:
                    net = ipaddress.ip_network(leaf, strict=False)
                except ValueError:
                    continue
                box = box or any(a in net for a in own if a.version == net.version)
    if _flag(row.get("destination_not")):
        box, anywhere = not (box or anywhere), False
    if not (box or anywhere):
        return False
    leaves = [leaf for token in _tokens(row.get("destination_port")) or ["any"]
              for leaf in _leaves(token, content)]
    if any(leaf.lower() == "any" for leaf in leaves):
        return box
    return any(_covers_port(leaf, ports) for leaf in leaves)


def _used(rows):
    """{name: label of the first row that names it} over `rows`."""
    out = {}
    for area, row in rows:
        label = f"{area} {row.get('description') or row.get('name') or row.get('uuid')}"
        fields = _REFERENCES + (("content",) if area == "alias" else ())
        for field in fields:
            for token in _tokens(row.get(field)):
                out.setdefault(token, label)
    return out


def _entry(area, row, **more):
    return {"area": area, "uuid": row["uuid"], "description": str(row.get("description") or ""),
            **more}


def opnsense_delete_plan(found, items, tag, prefix, way_in, named, owner="",
                         default_tag="[fundament]"):
    """What a converge run may delete: {delete, unmarked, kept, refused, automatic, digest,
    pass_refused}.

    `found` is {area: [row]} of the searches (every row of `rule` and `alias`, the other
    searched areas for what they name), `items` the area -> derived items of the run (an area
    is owned where it is a key), `way_in` {addresses, ports}: what the box answers on, and
    `named` the uuids the operator named as a way in to delete anyway.

    delete: marked (the description starts with `tag`), not derived now, and not kept. Kept:
    a marked alias something that remains names (a rule, another remaining alias, a row of
    another area), a marked rule of the box itself or of the legacy model. refused: a marked
    rule that may be the way in, unless named. unmarked: every item the run found and leaves;
    automatic rules are only counted. A run narrowed to one owner, or with a seed prefix under
    the default tag (the tag would match the other site's items on the box), deletes nothing:
    `pass_refused` says why. Rules go before aliases, an alias before the aliases it names.
    """
    plan = {"delete": [], "unmarked": [], "kept": [], "refused": [], "automatic": 0,
            "pass_refused": ""}
    owned = [area for area in AREAS if area in items]
    if owner:
        plan["pass_refused"] = "a run narrowed to one owner deletes nothing"
    elif prefix and tag == default_tag:
        plan["pass_refused"] = ("opnsense_converge_seed_prefix is set and the tag is the default "
                                "one: state a tag of the site's own first, or the tag would "
                                "match the items of the other site on this box")
    for area in owned:
        if area not in found:
            raise AnsibleFilterError(f"the {area} area is owned and was not searched")
    content = {str(row.get("name")): row.get("content") for row in found.get("alias") or []
               if row.get("name")}
    stale = {area: [] for area in AREAS}
    for area in owned:
        derived = {item["uuid"] for item in items[area]}
        for row in found[area]:
            if row.get("uuid") in derived:
                continue
            if row.get("is_automatic"):
                plan["automatic"] += 1
            elif not _marked(row, tag):
                plan["unmarked"].append(_entry(area, row))
            elif row.get("legacy"):
                plan["kept"].append(_entry(area, row, why="a legacy rule, outside the model "
                                                          "the API deletes from"))
            else:
                stale[area].append(row)
    named = set(named or [])
    rules = []
    for row in stale["rule"]:
        if _is_way_in(row, way_in or {}, content) and row["uuid"] not in named:
            plan["refused"].append(_entry("rule", row, why=(
                "may be the way in (the box itself, a port it answers on); name it with "
                "-e opnsense_converge_delete_way_in=" + json.dumps([row["uuid"]]))))
        else:
            rules.append(row)
    if plan["pass_refused"]:
        return _finish(plan, [])
    gone = {row["uuid"] for row in rules}
    standing = [("rule", row) for row in found.get("rule") or [] if row.get("uuid") not in gone]
    standing += [(area, row) for area, rows in found.items() if area not in AREAS for row in rows]
    candidates = {str(row.get("name")): row for row in stale["alias"]}
    while True:
        keeping = _used(standing + [("alias", row) for row in found.get("alias") or []
                                    if str(row.get("name")) not in candidates])
        held = {name: keeping[name] for name in candidates if name in keeping}
        if not held:
            break
        for name, who in held.items():
            plan["kept"].append(_entry("alias", candidates.pop(name),
                                       why=f"named by {who}"))
    aliases = []
    pending = dict(candidates)
    while pending:
        named_inside = _used([("alias", row) for row in pending.values()])
        outer = [n for n in pending if n not in named_inside] or list(pending)
        aliases += [pending.pop(name) for name in sorted(outer)]
    ordered = [("rule", row) for row in sorted(rules, key=_sort_key)]
    ordered += [("alias", row) for row in aliases]
    return _finish(plan, [_entry(area, row) for area, row in ordered])


def _sort_key(row):
    return (str(row.get("description") or ""), row["uuid"])


def _finish(plan, delete):
    plan["delete"] = delete
    plan["digest"] = hashlib.sha256(json.dumps(
        [[e["area"], e["uuid"], e["description"]] for e in delete]).encode()).hexdigest()[:16]
    return plan


def opnsense_delete_report(plan, confirmed=""):
    """The plan's lines, for every run: each delete, each unmarked item found, each kept and
    refused item with its reason, the digest of the set, and what the run does with it."""
    lines = []
    for area in AREAS:
        lines += [f"{area}: delete {e['uuid']} {e['description']}"
                  for e in plan["delete"] if e["area"] == area]
        lines += [f"{area}: unmarked found {e['uuid']} {e['description']}"
                  for e in plan["unmarked"] if e["area"] == area]
        lines += [f"{area}: kept {e['uuid']} {e['description']} ({e['why']})"
                  for e in plan["kept"] if e["area"] == area]
        lines += [f"{area}: refused {e['uuid']} {e['description']} ({e['why']})"
                  for e in plan["refused"] if e["area"] == area]
    if plan["automatic"]:
        lines.append(f"{plan['automatic']} automatic rule(s) of the box, left alone")
    if plan["pass_refused"]:
        lines.append("no delete pass: " + plan["pass_refused"])
    else:
        lines.append(f"delete set: {len(plan['delete'])} item(s), digest {plan['digest']}")
    if plan["delete"] and confirmed != plan["digest"]:
        lines.append("held back: nothing is deleted without -e "
                     f"opnsense_converge_delete_confirmed={plan['digest']}")
    return lines


def opnsense_delete_refusal(plan, confirmed):
    """Why a run given a digest may not write at all, "" where it may: the digest names a set
    this run did not compute (the box or the model moved since the check), or a pass that is
    refused."""
    if not confirmed:
        return ""
    if plan["pass_refused"]:
        return plan["pass_refused"]
    if confirmed != plan["digest"]:
        return (f"opnsense_converge_delete_confirmed is {confirmed}, but the set this run "
                f"computes has digest {plan['digest']}: the appliance or the model moved since "
                "the check. Run --check again and read the new set.")
    return ""


def opnsense_delete_steps(plan, confirmed):
    """The takeover steps that delete the set, in order: empty unless `confirmed` is its
    digest."""
    if not confirmed or opnsense_delete_refusal(plan, confirmed):
        return []
    return [{"op": "del", "area": e["area"], "uuid": e["uuid"],
             "description": e["description"]} for e in plan["delete"]]


class FilterModule:
    def filters(self):
        return {
            "opnsense_delete_plan": opnsense_delete_plan,
            "opnsense_delete_report": opnsense_delete_report,
            "opnsense_delete_refusal": opnsense_delete_refusal,
            "opnsense_delete_steps": opnsense_delete_steps,
        }
