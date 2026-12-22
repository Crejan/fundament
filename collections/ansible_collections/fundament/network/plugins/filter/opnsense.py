"""Comparing intended OPNsense policy against what the API reports.

The write side needs no search: setBase in ApiMutableModelControllerBase is an
upsert that accepts a caller-supplied uuid, so identity is derived in the repo
and every item is written with set<Item>/<uuid>. What is still needed is the
read side, because `--check` has to say what WOULD change, and that is a
comparison the API's own shapes make awkward enough to be worth testing:
get<Item>/<uuid> returns an option field as a map of every choice with a
`selected` flag, while the value it takes back is the comma-joined selection.
"""

import base64
import io
import ipaddress
import json
import re
import zipfile
from xml.etree import ElementTree

from ansible.errors import AnsibleFilterError

from fundament_model.opnsense import opnsense_uuid


def flatten(value):
    """One field of a get<Item> response as the scalar set<Item> would take."""
    if isinstance(value, dict):
        # A select field. Insertion order is the API's own option order, which
        # is what OPNsense itself joins on, so it is not re-sorted here.
        return ",".join(
            key for key, opt in value.items()
            if isinstance(opt, dict) and str(opt.get("selected", 0)) == "1"
        )
    if isinstance(value, bool):
        return "1" if value else "0"
    return "" if value is None else str(value)


def _tokens(text):
    """A multi-valued field as the set it is, however it was joined."""
    return {token.strip() for token in re.split(r"[,\n]", text) if token.strip()}


def same_value(want, have, from_select_map):
    """Whether two renderings of one field mean the same thing.

    OPNsense hands a multi-valued field back in ITS order and with ITS
    separator: an interface list sent as lan,opt1,opt2 returns opt2,opt1,lan,
    and alias content sent newline-separated returns comma-joined. Both are the
    same set, and comparing the strings made five items rewrite themselves on
    every run for ever while reporting success.

    A field that arrived as a select-map IS a set of options, so order cannot
    matter. Anything else with more than one token is compared the same way, so
    a separator the API chose is not drift. A genuinely different set still is,
    which is the property this must not lose.
    """
    if want == have:
        return True
    multi = from_select_map or len(_tokens(want)) > 1 or len(_tokens(have)) > 1
    return multi and _tokens(want) == _tokens(have)


def opnsense_diff(desired, current):
    """Fields of `desired` that `current` does not already carry.

    Only the fields the caller names are compared: everything else on the node
    belongs to whoever set it, and a converge run has no opinion about it. A
    dotted field (`source.network`) is a field of a container on the node.
    """
    if not current:
        return {field: {"from": None, "to": flatten(value)} for field, value in desired.items()}
    out = {}
    for field, value in desired.items():
        raw = _at(current, field)
        want = flatten(value)
        have = flatten(raw)
        if not same_value(want, have, isinstance(raw, dict)):
            out[field] = {"from": have, "to": want}
    return out


def opnsense_failures(results, ok_status=(200,), require_result=None):
    """Calls that did not come back cleanly, reduced to what is safe to print.

    The uri tasks carry the API key and secret, so they run under no_log and a
    failure there says only "censored" - which is undiagnosable, and worse than
    the leak it prevents. This picks the fields that identify the problem and
    NEVER the module arguments, so the caller can report a failure without
    knowing which parts of a result are sensitive.
    """
    failures = []
    for result in results or []:
        if result.get("skipped"):
            continue
        status = result.get("status")
        body = result.get("json") if isinstance(result.get("json"), dict) else {}
        # OPNsense answers a validation failure with HTTP 200 and result
        # "failed", so the status code alone does not say whether it worked.
        rejected = require_result is not None and body.get("result") != require_result
        if status in tuple(ok_status) and not result.get("failed") and not rejected:
            continue
        item = result.get("item")
        item = item if isinstance(item, dict) else {}
        failures.append({
            "uuid": item.get("uuid", "?"),
            "description": item.get("description", ""),
            "status": status if status is not None else "no response",
            "url": result.get("url", ""),
            "detail": _detail(result),
            # The field names only: a validation message can quote the value.
            "rejected_fields": sorted((body.get("validations") or {}).keys()),
        })
    return failures


def _detail(result):
    """One short, safe line about why a call failed."""
    if result.get("msg"):
        return str(result["msg"])[:200]
    body = result.get("json")
    if isinstance(body, dict):
        # `validations` can quote the value it rejected, which may be a secret.
        safe = {k: v for k, v in body.items() if k in ("status", "result", "message")}
        if safe:
            return str(safe)[:200]
    content = result.get("content")
    return str(content)[:200] if content else "no body"


def opnsense_ipsec_sessions(status, identities):
    """The IKE SAs whose peer is one of `identities`, of what `configctl ipsec list status`
    prints on the box: [{id, peer, connection}]. The sessions API sums a connection and ends
    it whole; the box's own listing names each peer. An answer of another shape fails: no
    session found has to mean none is there."""
    try:
        found = json.loads(status)
    except ValueError:
        raise AnsibleFilterError("configctl ipsec list status answered no JSON") from None
    if not isinstance(found, dict):
        raise AnsibleFilterError("configctl ipsec list status answered no connections")
    wanted = {name.lower() for name in identities}
    out = []
    for connection, entry in found.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("sas"), list):
            raise AnsibleFilterError(f"connection {connection}: no list of its sessions")
        for sa in entry["sas"]:
            peer = sa.get("remote-eap-id") or sa.get("remote-id")
            if not peer or not sa.get("uniqueid"):
                raise AnsibleFilterError(f"connection {connection}: a session without "
                                         "remote-id or uniqueid")
            if peer.lower() in wanted:
                out.append({"id": str(sa["uniqueid"]), "peer": peer, "connection": connection})
    return out


def opnsense_current_map(items, results, key):
    """uuid -> the node get<Item> returned, from the registered loop results.

    A uuid the box does not know still answers 200, with the item key absent or
    empty, so "not found" and "found" differ only by that emptiness.
    """
    current = {}
    for item, result in zip(items, results or [], strict=False):
        result = result or {}
        # A miss is not always empty: the Alias controller answers 200 with the
        # MODEL'S DEFAULTS - every select listed, nothing chosen - so a missing
        # item is indistinguishable from an existing empty one by status alone.
        # That is safe only because every managed item carries a non-empty
        # description, which the defaults never do, so a miss always differs in
        # at least one field and is always written. converge_area.yml asserts it.
        if result.get("status") == 404:
            current[item["uuid"]] = {}
            continue
        body = result.get("json") or {}
        current[item["uuid"]] = body.get(key) or {}
    return current


def opnsense_settings_node(result, key, subkey):
    """The model-root node a settings area converges, out of its GET response.

    Kea and Unbound keep `enabled` and the interface list on the model root
    rather than in an array item, so there is no uuid to address and the whole
    node is fetched and compared in one go. `subkey` may be a dotted path
    (`settings.nat`).
    """
    body = (result or {}).get("json") or {}
    node = _at(body.get(key) or {}, subkey) if subkey else body.get(key)
    return node if isinstance(node, dict) else {}


def opnsense_settings_body(node, key, subkey):
    """The set body of a settings area: the node under its key and (dotted) subkey."""
    return {key: _nest({subkey: node}) if subkey else node}


def opnsense_plan(items, current):
    """What a converge run would do, per area.

    `items` is the intended state - each entry {uuid, description, fields} -
    and `current` maps uuid to the node the API returned, or to an empty value
    for a uuid it does not know. Nothing is ever removed: an item that is on
    the box but not in `items` is simply absent from the plan; the marked ones of the filter
    rules and aliases are the delete pass's (opnsense_delete.py).
    """
    # NOT "update": dict.update is a method, and Jinja resolves a dot before a
    # key, so `plan.update` returned the bound method and the write task died
    # while templating its own loop - one fatal, no item lines, censored by
    # no_log. Same trap as the catalogue key `get`, one layer deeper.
    plan = {"to_create": [], "to_update": [], "unchanged": []}
    for item in items:
        uuid = item["uuid"]
        node = (current or {}).get(uuid) or {}
        changes = opnsense_diff(item["fields"], node)
        entry = {
            "uuid": uuid,
            "description": item.get("description", ""),
            "fields": item["fields"],
            "changes": changes,
        }
        if not node:
            plan["to_create"].append(entry)
        elif changes:
            plan["to_update"].append(entry)
        else:
            plan["unchanged"].append(entry)
    plan["changed"] = bool(plan["to_create"] or plan["to_update"])
    return plan


def opnsense_write_body(entry, key):
    """One write, built here rather than in Jinja.

    A dict literal with a variable key is the kind of expression that fails
    while a no_log task is templating its own parameters, which is censored and
    therefore undiagnosable. Built in a visible step, a mistake names itself.
    """
    return {
        "uuid": entry["uuid"],
        "description": entry.get("description", ""),
        "body": {key: _nest(entry["fields"])},
    }


# Fields whose value a report never shows, a change of them is said as a change.
SECRET_FIELDS = ("privkey", "psk")


def opnsense_plan_summary(plan):
    """One line per intended change, for the report a --check run leaves. A secret field's
    value is never in it."""
    lines = []
    for entry in plan.get("to_create", []):
        lines.append("create {} {}".format(entry["uuid"], entry["description"]))
    for entry in plan.get("to_update", []):
        fields = ", ".join(
            f"{name} changes" if name in SECRET_FIELDS
            else "{}: {} -> {}".format(name, change["from"], change["to"])
            for name, change in sorted(entry["changes"].items())
        )
        lines.append("update {} {} ({})".format(entry["uuid"], entry["description"], fields))
    return lines


def opnsense_secret_refs(items):
    """The slot refs the items name for their secret fields (`secrets`: field -> ref), once
    each, in order."""
    return list(dict.fromkeys(ref for rows in items.values() for item in rows
                              for ref in (item.get("secrets") or {}).values()))


def opnsense_with_secrets(items, values):
    """`items` with each secret field set to its slot's value (`values`: ref -> value); the
    refs go. Run under no_log: the result holds the secrets."""
    out = {}
    for area, rows in items.items():
        out[area] = [
            {k: v for k, v in dict(item, fields=dict(
                item["fields"], **{field: values[ref]
                                   for field, ref in (item.get("secrets") or {}).items()})
            ).items() if k != "secrets"} for item in rows]
    return out


def opnsense_wireguard_clashes(items, found):
    """What on the appliance stands in the way of the derived instances and peers and is no
    item of the model's: an instance of the name or the number (the device is wg<number>,
    two instances of one number write one file), a peer of the name or of the key at the
    same endpoint. Nothing is taken over: a hand-made tunnel may be the way in."""
    out = []
    for area, noun in (("wg_server", "instance"), ("wg_client", "peer")):
        wanted = items.get(area) or []
        derived = {item["uuid"] for item in wanted}
        for row in found.get(area) or []:
            if row.get("uuid") in derived:
                continue
            for item in wanted:
                have = item["fields"]
                if area == "wg_server":
                    hit = (_low(row.get("name")) == _low(have["name"])
                           or str(row.get("instance", "")) == have["instance"])
                else:
                    where = (str(row.get("serveraddress", "")), str(row.get("serverport", "")))
                    hit = (_low(row.get("name")) == _low(have["name"])
                           or (row.get("pubkey") == have["pubkey"]
                               and where == (have.get("serveraddress", ""),
                                             have.get("serverport", ""))))
                if hit:
                    out.append("hand-made {} {} ({}) holds the name or the key of {}".format(
                        noun, row.get("name") or "?", row.get("uuid"), item["description"]))
    return out


def opnsense_wireguard_reads(items, endpoints):
    """The reads the bounce check makes, peers first: {area: its endpoint, uuid}."""
    by_name = {e["name"]: e for e in endpoints}
    return [{"area": by_name[area], "uuid": item["uuid"]}
            for area in ("wg_client", "wg_server") for item in items.get(area) or []]


def opnsense_wireguard_bounces(items, server_reads, client_reads):
    """The instances this run would rewrite while they stand on the box. The service renders
    an instance's file from its own fields and from its peers', and with routes on (what the
    model derives) a changed file takes the instance's addresses and routes off and
    registers the interface again: traffic through it stops for the moment. An instance that
    is not yet on the box is no such case, nor is a run that changes nothing."""
    servers = items.get("wg_server") or []
    clients = items.get("wg_client") or []
    now_servers = opnsense_current_map(servers, server_reads, "server")
    now_clients = opnsense_current_map(clients, client_reads, "client")
    moved_clients = set()
    for entry in clients:
        node = now_clients.get(entry["uuid"]) or {}
        if not flatten(node.get("name")) or opnsense_diff(entry["fields"], node):
            moved_clients.add(entry["uuid"])
    out = []
    for entry in servers:
        node = now_servers.get(entry["uuid"]) or {}
        if not flatten(node.get("name")):
            continue
        peers = _tokens(entry["fields"].get("peers", ""))
        if opnsense_diff(entry["fields"], node) or peers & moved_clients:
            out.append(entry["fields"]["name"])
    return out


def opnsense_search_rows(results):
    """{area name: [row]} from the registered search loop of tasks/search.yml.

    A search that answers 200 without `rows` is not an empty area: it is an
    endpoint that does not search, and an empty answer would let a takeover
    believe there is nothing in its way.
    """
    found = {}
    for result in results or []:
        area = (result.get("item") or {}).get("name", "?")
        body = result.get("json")
        if not isinstance(body, dict) or not isinstance(body.get("rows"), list):
            raise ValueError(f"search of {area} answered without rows: {_detail(result)}")
        found[area] = body["rows"]
    return found


def _at(node, path):
    """The value at a dotted field path: get<Item> nests a container
    (`option_data.boot_file_name`), a flat reader keys it flat."""
    if path in node:
        return node[path]
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def _nest(fields):
    """{'a.b': v} as {'a': {'b': v}}, the shape set<Item> takes."""
    out = {}
    for path, value in fields.items():
        *parents, leaf = path.split(".")
        node = out
        for key in parents:
            node = node.setdefault(key, {})
        node[leaf] = value
    return out


def opnsense_patch_diff(fields, node):
    """{path: {from, to}} for each patched field `node` does not already carry."""
    changes = {}
    for path, value in fields.items():
        raw = _at(node, path)
        have, want = flatten(raw), flatten(value)
        if not same_value(want, have, isinstance(raw, dict)):
            changes[path] = {"from": have, "to": want}
    return changes


def opnsense_patch_plan(patches, results, key):
    """What a patch of existing items needs: {to_patch, unchanged, changed}.

    A patch owns a few fields of an item someone else made, addressed by the
    uuid the caller found. It never creates: setBase would upsert an unknown
    uuid into a new, nearly empty item, so a read that comes back empty fails
    here. The body carries only the patched fields; setBase sets the keys it is
    given and leaves the rest of the node as it was.
    """
    results = results or []
    if len(results) != len(patches):
        raise ValueError(f"{len(patches)} {key} patch(es) but {len(results)} read(s)")
    plan = {"to_patch": [], "unchanged": []}
    for patch, result in zip(patches, results, strict=False):
        result = result or {}
        node = (result.get("json") or {}).get(key) or {}
        if result.get("status") == 404 or not node:
            what = patch.get("description") or patch["uuid"]
            raise ValueError(f"{key} {what} is not on the box; a patch never creates it")
        changes = opnsense_patch_diff(patch["fields"], node)
        entry = {"uuid": patch["uuid"], "description": patch.get("description", ""),
                 "fields": patch["fields"], "changes": changes,
                 "body": {key: _nest(patch["fields"])}}
        plan["to_patch" if changes else "unchanged"].append(entry)
    plan["changed"] = bool(plan["to_patch"])
    return plan


def opnsense_patch_summary(entries):
    """One line per patched field: `pending` (to be written) or `ok` (already so)."""
    lines = []
    for entry in entries:
        for path, value in entry["fields"].items():
            change = entry["changes"].get(path)
            what = (f"""{path} {change["from"] or "''"} -> {change["to"] or "''"}""" if change
                    else "{} {}".format(path, flatten(value) or "''"))
            lines.append("{} {} {}: {}".format("pending" if change else "ok",
                                          entry["uuid"], entry["description"], what))
    return lines


TAKEOVER_EXPECT = {"del": "deleted", "set": "saved"}


def opnsense_takeover_calls(steps, endpoints, base_url):
    """Each takeover step as the call that performs it: url, body (a set's fields under
    the area's key, nested) and the `result` OPNsense answers when it took (`deleted`,
    `saved`)."""
    paths = {area["name"]: area for area in endpoints}
    calls = []
    for step in steps or []:
        area = paths.get(step["area"]) or {}
        path = area.get(step["op"] + "_path")
        if not path or step["op"] not in TAKEOVER_EXPECT:
            raise ValueError("no {}_path for area {}".format(step["op"], step["area"]))
        calls.append({
            "area": step["area"],
            "uuid": step["uuid"],
            "url": "{}{}/{}".format(base_url, path, step["uuid"]),
            "body": {area["key"]: _nest(step["fields"])} if step["op"] == "set" else {},
            "expect": TAKEOVER_EXPECT[step["op"]],
            "summary": f"{step['op']} {step['area']} {step['uuid']} {step['description']}",
        })
    return calls


def _cidr(text):
    return str(ipaddress.ip_network(str(text).strip(), strict=False))


def _subnet_uuids(found):
    """{cidr: uuid} of the appliance's Kea subnets (searchSubnet rows)."""
    out = {}
    for entry in found or []:
        cidr = _cidr(entry["subnet"])
        if cidr in out:
            raise AnsibleFilterError(f"two Kea subnets for {cidr}")
        out[cidr] = entry["uuid"]
    return out


def opnsense_resolve_subnets(items, subnets, found):
    """`items` with each list field joined by lines, as the API takes it, and each
    reservation's `subnet` pointing at the subnet that stands.

    Where the model owns the subnets (`subnet4` in items) the derived uuid is right. Where
    they are hand-made it is looked up by prefix; a segment whose subnet the appliance
    lacks fails, naming it.
    """
    items = {area: [dict(i, fields={k: "\n".join(v) if isinstance(v, list) else v
                                    for k, v in i["fields"].items()}) for i in rows]
             for area, rows in items.items()}
    if "subnet4" in items or "reservation" not in items:
        return items
    standing = _subnet_uuids(found)
    missing = sorted({subnets[i["fields"]["subnet"]] for i in items["reservation"]
                      if subnets[i["fields"]["subnet"]] not in standing})
    if missing:
        raise AnsibleFilterError("no Kea subnet for {} on the appliance".format(", ".join(missing)))
    out = dict(items)
    out["reservation"] = [
        dict(i, fields=dict(i["fields"], subnet=standing[subnets[i["fields"]["subnet"]]]))
        for i in items["reservation"]]
    return out


def opnsense_resolve_patches(patches, subnets, found):
    """`patches` addressed by the uuid of the hand-made subnet holding each prefix."""
    if not patches:
        return {}
    standing = _subnet_uuids(found)
    problems = [p["cidr"] for p in patches.get("subnet4", []) if p["cidr"] not in standing]
    if problems:
        raise AnsibleFilterError(f"no Kea subnet for {', '.join(problems)} on the appliance")
    return {"subnet4": [dict(uuid=standing[p["cidr"]], description=p["description"],
                             fields=p["fields"]) for p in patches.get("subnet4", [])]}


SEQUENCED = ("rule", "outbound", "forward")
# The firewall's own bound on a sequence (FilterSequenceField, DNatSequenceField).
SEQUENCE_MAX = 999999


def opnsense_sequence(items, base):
    """`items` with each rule's `sequence` (1, 2, ... in the model's order) moved past
    `base`: the derived rules hold base+1 to base+N, so a hand-made rule sits ahead of them
    below that and after them above it."""
    base = int(base)
    out = {}
    for area, rows in items.items():
        if area not in SEQUENCED:
            out[area] = rows
            continue
        out[area] = [dict(i, fields=dict(i["fields"],
                                         sequence=str(base + int(i["fields"]["sequence"]))))
                     for i in rows]
        if rows and int(out[area][-1]["fields"]["sequence"]) > SEQUENCE_MAX:
            raise AnsibleFilterError(
                f"{area}: sequence base {base} puts the last rule past {SEQUENCE_MAX}")
    return out


def opnsense_adopt_subnets(items, found):
    """Where the model owns the subnets, a subnet standing on the box with a derived one's
    prefix IS that subnet: its uuid replaces the derived one and the reservations follow,
    so a hand-made subnet keeps its uuid and its own reservations. Kea refuses a second
    subnet of one prefix (a UniqueConstraint on `subnet`), so writing the derived uuid
    beside it would fail validation. `adopts` marks the item for opnsense_foreign: a
    subnet no run has written yet (its description another's) is a takeover."""
    if "subnet4" not in items:
        return items
    standing = _subnet_uuids(found)
    moved, subnets = {}, []
    for item in items["subnet4"]:
        uuid = standing.get(_cidr(item["fields"]["subnet"]))
        if uuid is None or uuid == item["uuid"]:
            subnets.append(item)
            continue
        moved[item["uuid"]] = uuid
        subnets.append(dict(item, uuid=uuid, adopts=True))
    out = dict(items, subnet4=subnets)
    if "reservation" in items:
        out["reservation"] = [
            dict(r, fields=dict(r["fields"],
                                subnet=moved.get(r["fields"]["subnet"], r["fields"]["subnet"])))
            for r in items["reservation"]]
    return out


def _low(value):
    return str(value or "").strip().lower()


def _clashes(area, fields, entry):
    """Whether a foreign item holds what `fields` claims: a reservation's MAC or address,
    an override's name, a forwarded domain, a subnet's prefix, a source NAT of one source on
    one interface, a forward of one port on one interface."""
    if area == "reservation":
        return (_low(entry.get("hw_address")) == fields["hw_address"]
                or _low(entry.get("ip_address")) == fields["ip_address"])
    if area == "subnet4":
        return _cidr(entry.get("subnet")) == _cidr(fields["subnet"])
    if area == "outbound":
        return (_low(entry.get("interface")), _low(entry.get("source_net"))) == (
            fields["interface"].lower(), fields["source_net"].lower())
    if area == "forward":
        return (_low(entry.get("interface")), _low(entry.get("protocol")),
                _low(entry.get("destination.port"))) == (
            fields["interface"].lower(), fields["protocol"].lower(), fields["destination.port"])
    if area == "unbound_forward":
        # A second forward of one domain joins the first's server set: the domain is the claim.
        return _low(entry.get("domain")).rstrip(".") == fields["domain"].lower()
    return (_low(entry.get("hostname")), _low(entry.get("domain"))) == (
        fields["hostname"].lower(), fields["domain"].lower())


def _label(area, entry):
    if area == "reservation":
        return f"{entry.get('hostname')} {entry.get('ip_address')} {entry.get('hw_address')}"
    if area == "subnet4":
        return f"{entry.get('subnet')} {entry.get('description') or ''}".strip()
    if area == "outbound":
        return "{} {} -> {}".format(entry.get("interface"), entry.get("source_net"),
                                    entry.get("target") or "interface address")
    if area == "forward":
        return "{} {} {} -> {}:{}".format(entry.get("interface"), entry.get("protocol"),
                                          entry.get("destination.port"), entry.get("target"),
                                          entry.get("local-port"))
    if area == "unbound_forward":
        return "{} -> {}@{}".format(entry.get("domain"), entry.get("server"),
                                    entry.get("port") or 53)
    return "{}.{} -> {}".format(entry.get("hostname"), entry.get("domain"), entry.get("server"))


FOREIGN_AREAS = ("reservation", "host", "unbound_forward", "subnet4", "outbound", "forward")


def opnsense_foreign(items, current):
    """{takeover: [...], foreign: [...]} for every item on the box the model did not derive.

    An item whose uuid is not derived is foreign: when it carries what a row claims
    (_clashes) the row has to take it over, once; any other is reported and never touched.
    A foreign item clashing with two rows is listed twice. The box's automatic NAT rules are
    no items. An adopted subnet (opnsense_adopt_subnets) whose description no run has
    written yet is a takeover too: the run rewrites a subnet somebody made.
    """
    out = {"takeover": [], "foreign": []}
    for area in FOREIGN_AREAS:
        if area not in items:
            continue
        wanted = items[area]
        derived = {item["uuid"]: item for item in wanted}
        for entry in current.get(area) or []:
            if entry.get("is_automatic"):
                continue
            mine = derived.get(entry.get("uuid"))
            if mine is not None:
                written = _low(entry.get("description")) == mine["description"].lower()
                if "adopts" in mine and not written:
                    out["takeover"].append({"area": area, "uuid": entry.get("uuid"),
                                            "label": _label(area, entry),
                                            "for_uuid": mine["uuid"],
                                            "name": mine["description"], "adopt": True})
                continue
            hits = [item for item in wanted if _clashes(area, item["fields"], entry)]
            base = {"area": area, "uuid": entry.get("uuid"), "label": _label(area, entry)}
            if not hits:
                out["foreign"].append(base)
            for item in hits:
                out["takeover"].append(dict(base, for_uuid=item["uuid"], name=item["description"]))
    return out


def opnsense_takeover_steps(items, foreign):
    """The takeover, in the order it must run: per derived item, every foreign item in its way
    is deleted, then the derived item is written.

    Never the other way round: whether the model refuses a second reservation for one MAC or
    address is not established, and either answer is wrong. A foreign item in the way of two
    rows is deleted before the first of them. An adopted subnet is neither deleted nor
    written here: it keeps its uuid, and the converge rewrites it in place.
    """
    blocking = {}
    for entry in foreign.get("takeover") or []:
        blocking.setdefault((entry["area"], entry["for_uuid"]), []).append(entry)
    steps, deleted = [], set()
    for area in FOREIGN_AREAS:
        for item in items.get(area, []):
            olds = [o for o in blocking.get((area, item["uuid"])) or [] if not o.get("adopt")]
            if not olds:
                continue
            for old in olds:
                if (area, old["uuid"]) in deleted:
                    continue
                deleted.add((area, old["uuid"]))
                steps.append({"op": "del", "area": area, "uuid": old["uuid"],
                              "description": f"{old['label']} (for {item['description']})"})
            steps.append({"op": "set", "area": area, "uuid": item["uuid"],
                          "description": item["description"], "fields": item["fields"]})
    return steps


def opnsense_owner_items(items, owned, owner):
    """`items` narrowed to one owner's reservations and DNS overrides (`owned`: owner ->
    uuids); an owner with no item fails, naming it."""
    uuids = set(owned.get(owner) or ())
    if not uuids:
        raise AnsibleFilterError(f"{owner}: no reservation or DNS override derives for it")
    return {area: [i for i in items.get(area, []) if i["uuid"] in uuids]
            for area in ("reservation", "host") if area in items}


def opnsense_foreign_report(foreign):
    """One line per foreign item, for the report every run leaves."""
    lines = ["{} {} {} {} -> {}".format("adopt" if e.get("adopt") else "takeover", e["area"],
                                        e["uuid"], e["label"], e["name"])
             for e in foreign.get("takeover") or []]
    lines += ["foreign, left alone: {} {} {}".format(e["area"], e["uuid"], e["label"])
              for e in foreign.get("foreign") or []]
    return lines


def opnsense_cert_held(result, key):
    """{csr, crt}: the request and the certificate a get of a trust certificate returned.

    The same read carries the private key (`prv_payload`); this is the one place its
    result is opened, and nothing else of the node leaves it. A miss is two empty strings.
    """
    body = (result or {}).get("json")
    node = (body.get(key) if isinstance(body, dict) else None) or {}
    return {"csr": str(node.get("csr_payload") or ""), "crt": str(node.get("crt_payload") or "")}


def opnsense_cert_install(entry, key, certificate):
    """The set body that puts a signed certificate on the item that made the request.

    `import_csr` keeps the item's key and checks the certificate against the authorities
    the box trusts; the request fields stay out, or the box would make a new key.
    """
    fields = entry["fields"]
    return {key: {"descr": fields["descr"], "refid": fields["refid"], "action": "import_csr",
                  "crt_payload": certificate}}


# What a password write must leave of root's account as it was: whoever loses one of these
# may no longer log in.
ROOT_KEPT = ("name", "uid", "disabled", "expires", "shell", "group_memberships", "priv",
             "authorizedkeys")


def opnsense_password_refusal(value):
    """Why `value` must not become a login password, "" where it may. Never quotes it."""
    text = str(value)
    if re.match(r"\$[0-9a-z]+\$", text):
        return "holds a password hash, and the box takes the password itself"
    if not re.fullmatch(r"[ -~]+", text):
        return "holds a character outside printable ASCII, which a console may not type"
    if text != text.strip():
        return "begins or ends with a space"
    return ""


def opnsense_root_problems(before, after):
    """What a read of root's account after a password write does not show as it should,
    against the read before it. `pwd_changed_at` is the one sign of a new password: the user
    API never returns the password or its hash."""
    if not after:
        return ["the account could not be read back"]
    problems = []
    if after.get("pwd_changed_at") in (None, "", before.get("pwd_changed_at")):
        problems.append("it shows no new password change time")
    kept = {field: flatten(before.get(field)) for field in ROOT_KEPT}
    return problems + [f"its {field} changed" for field in opnsense_diff(kept, after)]


def _root_hash(config):
    """The password field of the one account root in a downloaded configuration, None where
    `config` is no whole configuration or holds no such account."""
    try:
        tree = ElementTree.fromstring(str(config).strip().encode())
    except ElementTree.ParseError:
        return None
    if tree.tag != "opnsense":
        return None
    roots = [user for user in tree.findall("system/user")
             if (user.findtext("name"), user.findtext("uid")) == ("root", "0")]
    return roots[0].findtext("password", "") if len(roots) == 1 else None


def opnsense_root_password_state(config, password):
    """How root's hash in the box's configuration `config` stands to `password`. `state` is
    same, differs, unverifiable (`form` then names the hash's scheme, never the hash) or
    unread. The box stores bcrypt, or SHA-512 crypt under password-policy compliance
    (Auth/User.php, generatePasswordHash, stable/26.1)."""
    try:
        from passlib.hash import bcrypt, sha512_crypt
    except ImportError as exc:
        raise AnsibleFilterError(
            "fundament.network.opnsense_root_password_state needs passlib and bcrypt, "
            "dependencies of fundament-cli; an installed release carries them, a source "
            "checkout gets them with `make sync`") from exc
    held = _root_hash(config)
    if held is None:
        return {"state": "unread"}
    scheme, secret = None, str(password).encode()
    if re.match(r"\$2[aby]\$", held):
        # bcrypt reads 72 bytes: the box hashes and checks no more, the library refuses more.
        scheme, secret = bcrypt, secret[:72]
    elif held.startswith("$6$"):
        scheme = sha512_crypt
    if scheme:
        try:
            return {"state": "same" if scheme.verify(secret, held) else "differs"}
        except ValueError:
            pass
    prefix = re.match(r"\$[0-9a-z-]+\$", held)
    form = (f"a hash starting {prefix[0]}" if prefix else
            "a value that is no crypt hash" if held else "empty")
    return {"state": "unverifiable", "form": form}


def zip_b64(text, name):
    """`text` as the one member of a zip, base64: what the portal's save_template takes. A
    fixed date, so the same template is the same upload."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), text)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class FilterModule:
    def filters(self):
        return {
            "opnsense_current_map": opnsense_current_map,
            "opnsense_ipsec_sessions": opnsense_ipsec_sessions,
            "opnsense_uuid": opnsense_uuid,
            "opnsense_diff": opnsense_diff,
            "same_value": same_value,
            "opnsense_failures": opnsense_failures,
            "opnsense_plan": opnsense_plan,
            "opnsense_write_body": opnsense_write_body,
            "opnsense_settings_node": opnsense_settings_node,
            "opnsense_settings_body": opnsense_settings_body,
            "opnsense_sequence": opnsense_sequence,
            "opnsense_adopt_subnets": opnsense_adopt_subnets,
            "opnsense_plan_summary": opnsense_plan_summary,
            "opnsense_secret_refs": opnsense_secret_refs,
            "opnsense_with_secrets": opnsense_with_secrets,
            "opnsense_wireguard_clashes": opnsense_wireguard_clashes,
            "opnsense_wireguard_bounces": opnsense_wireguard_bounces,
            "opnsense_wireguard_reads": opnsense_wireguard_reads,
            "opnsense_patch_plan": opnsense_patch_plan,
            "opnsense_patch_summary": opnsense_patch_summary,
            "opnsense_search_rows": opnsense_search_rows,
            "opnsense_takeover_calls": opnsense_takeover_calls,
            "opnsense_resolve_subnets": opnsense_resolve_subnets,
            "opnsense_resolve_patches": opnsense_resolve_patches,
            "opnsense_foreign": opnsense_foreign,
            "opnsense_takeover_steps": opnsense_takeover_steps,
            "opnsense_foreign_report": opnsense_foreign_report,
            "opnsense_owner_items": opnsense_owner_items,
            "opnsense_cert_held": opnsense_cert_held,
            "opnsense_cert_install": opnsense_cert_install,
            "opnsense_password_refusal": opnsense_password_refusal,
            "opnsense_root_password_state": opnsense_root_password_state,
            "opnsense_root_problems": opnsense_root_problems,
            "zip_b64": zip_b64,
        }
