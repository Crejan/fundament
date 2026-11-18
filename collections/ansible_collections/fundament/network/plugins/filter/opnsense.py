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
import re
import zipfile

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


def opnsense_diff(desired, current, ignore=None):
    """Fields of `desired` that `current` does not already carry.

    Only the fields the caller names are compared: everything else on the node
    belongs to whoever set it, and a converge run has no opinion about it.
    `ignore` names fields that are still SENT but never compared - `sequence`
    on a rule comes back from getRule via setCopySequence() as a value the
    model computed, and comparing it would report drift on every run.
    """
    skip = set(ignore or ())
    if not current:
        return {field: {"from": None, "to": flatten(value)}
                for field, value in desired.items() if field not in skip}
    out = {}
    for field, value in desired.items():
        if field in skip:
            continue
        raw = current.get(field)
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
    node is fetched and compared in one go.
    """
    body = (result or {}).get("json") or {}
    return ((body.get(key) or {}).get(subkey)) or {}


def opnsense_plan(items, current, ignore=None):
    """What a converge run would do, per area.

    `items` is the intended state - each entry {uuid, description, fields} -
    and `current` maps uuid to the node the API returned, or to an empty value
    for a uuid it does not know. Nothing is ever removed: an item that is on
    the box but not in `items` is simply absent from the plan.
    """
    # NOT "update": dict.update is a method, and Jinja resolves a dot before a
    # key, so `plan.update` returned the bound method and the write task died
    # while templating its own loop - one fatal, no item lines, censored by
    # no_log. Same trap as the catalogue key `get`, one layer deeper.
    plan = {"to_create": [], "to_update": [], "unchanged": []}
    for item in items:
        uuid = item["uuid"]
        node = (current or {}).get(uuid) or {}
        changes = opnsense_diff(item["fields"], node, ignore)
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
        "body": {key: entry["fields"]},
    }


def opnsense_plan_summary(plan):
    """One line per intended change, for the report a --check run leaves."""
    lines = []
    for entry in plan.get("to_create", []):
        lines.append("create {} {}".format(entry["uuid"], entry["description"]))
    for entry in plan.get("to_update", []):
        fields = ", ".join(
            "{}: {} -> {}".format(name, change["from"], change["to"])
            for name, change in sorted(entry["changes"].items())
        )
        lines.append("update {} {} ({})".format(entry["uuid"], entry["description"], fields))
    return lines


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
    """Each takeover step as the call that performs it: url, body and the
    `result` OPNsense answers when it took (`deleted`, `saved`)."""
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
            "body": step.get("body") or {},
            "expect": TAKEOVER_EXPECT[step["op"]],
            "summary": f"{step['op']} {step['area']} {step['uuid']} {step['description']}",
        })
    return calls


def _subnet_uuids(found):
    """{cidr: uuid} of the appliance's Kea subnets (searchSubnet rows). Hand-made and not
    converged: the uuid is only a reference here."""
    out = {}
    for entry in found or []:
        cidr = str(ipaddress.ip_network(str(entry["subnet"]).strip(), strict=False))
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


def _low(value):
    return str(value or "").strip().lower()


def _clashes(area, fields, entry):
    """Whether a foreign item holds what `fields` claims."""
    if area == "reservation":
        return (_low(entry.get("hw_address")) == fields["hw_address"]
                or _low(entry.get("ip_address")) == fields["ip_address"])
    return (_low(entry.get("hostname")), _low(entry.get("domain"))) == (
        fields["hostname"].lower(), fields["domain"].lower())


def _label(area, entry):
    if area == "reservation":
        return f"{entry.get('hostname')} {entry.get('ip_address')} {entry.get('hw_address')}"
    return "{}.{} -> {}".format(entry.get("hostname"), entry.get("domain"), entry.get("server"))


FOREIGN_AREAS = ("reservation", "host")


def opnsense_foreign(items, current):
    """{takeover: [...], foreign: [...]} for every item on the box the model did not derive.

    An item whose uuid is not derived is foreign: when it carries a row's MAC or address (a
    reservation) or a row's name (an override) the row has to take it over, once; any other
    is reported and never touched. A foreign item clashing with two rows is listed twice.
    """
    out = {"takeover": [], "foreign": []}
    for area in FOREIGN_AREAS:
        if area not in items:
            continue
        wanted = items[area]
        derived = {item["uuid"] for item in wanted}
        for entry in current.get(area) or []:
            if entry.get("uuid") in derived:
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
    rows is deleted before the first of them. The body is the set<Item> body, keyed by the
    area name, which is the catalogue key for both areas this runs on.
    """
    blocking = {}
    for entry in foreign.get("takeover") or []:
        blocking.setdefault((entry["area"], entry["for_uuid"]), []).append(entry)
    steps, deleted = [], set()
    for area in FOREIGN_AREAS:
        for item in items.get(area, []):
            olds = blocking.get((area, item["uuid"]))
            if not olds:
                continue
            for old in olds:
                if (area, old["uuid"]) in deleted:
                    continue
                deleted.add((area, old["uuid"]))
                steps.append({"op": "del", "area": area, "uuid": old["uuid"],
                              "description": f"{old['label']} (for {item['description']})",
                              "body": {}})
            steps.append({"op": "set", "area": area, "uuid": item["uuid"],
                          "description": item["description"], "body": {area: item["fields"]}})
    return steps


def opnsense_foreign_report(foreign):
    """One line per foreign item, for the report every run leaves."""
    lines = ["takeover {} {} {} -> {}".format(e["area"], e["uuid"], e["label"], e["name"])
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
            "opnsense_uuid": opnsense_uuid,
            "opnsense_diff": opnsense_diff,
            "same_value": same_value,
            "opnsense_failures": opnsense_failures,
            "opnsense_plan": opnsense_plan,
            "opnsense_write_body": opnsense_write_body,
            "opnsense_settings_node": opnsense_settings_node,
            "opnsense_plan_summary": opnsense_plan_summary,
            "opnsense_patch_plan": opnsense_patch_plan,
            "opnsense_patch_summary": opnsense_patch_summary,
            "opnsense_search_rows": opnsense_search_rows,
            "opnsense_takeover_calls": opnsense_takeover_calls,
            "opnsense_resolve_subnets": opnsense_resolve_subnets,
            "opnsense_resolve_patches": opnsense_resolve_patches,
            "opnsense_foreign": opnsense_foreign,
            "opnsense_takeover_steps": opnsense_takeover_steps,
            "opnsense_foreign_report": opnsense_foreign_report,
            "opnsense_cert_held": opnsense_cert_held,
            "opnsense_cert_install": opnsense_cert_install,
            "zip_b64": zip_b64,
        }
