# Verda (DataCrunch) Public API client + provisioning logic behind the verda_*
# modules. All HTTP goes through VerdaClient._request (the single seam unit tests
# mock).
#
# The shapes below are READ FROM the vendor SDK source, not inferred from our
# own use: github.com/verda-cloud/sdk-python, package `verda`, Apache-2.0 - the
# renamed DataCrunch-io/datacrunch-python, same GitHub repository id.
#   - POST /instances body carries startup_script_id and existing_volumes (the
#     way to attach an existing volume to a NEW instance); returns the id as text
#   - PUT  /instances {id:[...], action, volume_ids} ; delete + volume_ids:[]
#     KEEPS (detaches) all volumes, omitting volume_ids DELETES the OS volume
#   - PUT  /volumes {id:[...], action:'attach'|'detach', instance_id} - BOTH
#     halves require the instance to be offline
#   - POST /scripts {name, script} -> bare id as text
# Read from the provider's own public OpenAPI schema (GET /v1/openapi.json, no token), not the SDK:
#   - POST /instances also takes `startup_script`, an inline script "for this instance only", which
#     runs once on first boot as root, is not stored in the project's script list and cannot be
#     read back through /v1/scripts; it is the body field that carries a throwaway host key
#   - GET  /volumes fields: size (GB), location, instance_id, type, is_os_volume,
#     target, instances[]. An NFS share IS a volume of type NVMe_Shared; its
#     export path is `pseudo_path` and `mount_command` is a ready-made mount
#     line. There is no /shares endpoint
#   - GET  /instance-types raw fields price_per_hour, spot_price, supported_os
#   - GET  /instance-availability -> [{location_code, availabilities:[type,...]}]
#   - error body {code, message}; 503 code=service_unavailable == no capacity
# Not expressible in the SDK, so still open: cloning a volume into another
# region (VolumesService.clone sends no location).
from __future__ import annotations

import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

from ansible.module_utils.urls import open_url

DEFAULT_API_BASE = "https://api.verda.com/v1"

# VolumeTypes.SFS in the vendor SDK. A share is a volume, so it has no endpoint
# of its own and is told apart by this type alone.
SHARE_VOLUME_TYPE = "NVMe_Shared"


class VerdaError(Exception):
    """Any Verda client/usage error (bad input, unresolved image, etc.)."""


class VerdaAPIError(VerdaError):
    """A non-2xx API response. Carries the HTTP status + API code/message."""

    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message
        super().__init__(
            f"Verda API error (HTTP {status}, code={code}): {message}"
        )


class CapacityError(VerdaAPIError):
    """503 service_unavailable - no capacity for this (type, location)."""


def _parse(text):
    if not text:
        return None
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return text


class VerdaClient:
    """Thin Verda Public API client. Auth is lazy + cached (client_credentials)."""

    def __init__(self, client_id, client_secret, api_base=DEFAULT_API_BASE, timeout=60):
        self.client_id = client_id
        self.client_secret = client_secret
        self.api_base = (api_base or DEFAULT_API_BASE).rstrip("/")
        self.timeout = timeout
        self._token = None

    # --- the one HTTP method the tests mock ---------------------------------
    def _request(self, method, path, body=None, query=None, auth=True):
        url = self.api_base + path
        if query:
            url = url + "?" + urlencode({k: v for k, v in query.items() if v is not None})
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + self._token_value()
        data = json.dumps(body).encode("utf-8") if body is not None else None
        try:
            resp = open_url(
                url, data=data, headers=headers, method=method,
                timeout=self.timeout, validate_certs=True,
            )
            status = resp.getcode()
            text = resp.read()
        except HTTPError as e:
            status = e.code
            text = e.read()
        except URLError as e:
            raise VerdaError(f"HTTP {method} {url} failed: {e}") from e
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        return status, _parse(text)

    # --- auth ---------------------------------------------------------------
    def authenticate(self):
        status, data = self._request(
            "POST", "/oauth2/token",
            body={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            auth=False,
        )
        if status >= 400 or not isinstance(data, dict) or "access_token" not in data:
            raise VerdaError(f"authentication failed (HTTP {status})")
        self._token = data["access_token"]
        return self._token

    def _token_value(self):
        if not self._token:
            self.authenticate()
        return self._token

    def _raise_for_status(self, status, data):
        if 200 <= status < 300:
            return
        code = data.get("code") if isinstance(data, dict) else None
        msg = data.get("message") if isinstance(data, dict) else None
        if status == 503 or code == "service_unavailable":
            raise CapacityError(status, code, msg or "service unavailable (no capacity)")
        raise VerdaAPIError(status, code, msg or (data if isinstance(data, str) else str(data)))

    def _get(self, path, query=None):
        status, data = self._request("GET", path, query=query)
        self._raise_for_status(status, data)
        return data

    # --- images -------------------------------------------------------------
    def list_images(self):
        return self._get("/images")

    def resolve_image(self, name=None, image_type=None):
        """Resolve an image by friendly name or by image_type slug.

        Returns {'id': ..., 'image_type': ...}. Raises VerdaError listing the
        available values on a miss (fixes the "sequence was empty" failure mode).
        """
        if not name and not image_type:
            raise VerdaError("resolve_image needs a name or an image_type")
        images = self.list_images() or []
        for img in images:
            if name is not None and img.get("name") == name:
                return {"id": img.get("id"), "image_type": img.get("image_type", "")}
            if image_type is not None and img.get("image_type") == image_type:
                return {"id": img.get("id"), "image_type": img.get("image_type", "")}
        if name is not None:
            key = f"name '{name}'"
            available = sorted(i.get("name", "") for i in images)
        else:
            key = f"image_type '{image_type}'"
            available = sorted(i.get("image_type", "") for i in images)
        raise VerdaError(f"image {key} not found; available: {available}")

    # --- catalog ------------------------------------------------------------
    def list_instance_types(self, currency="usd"):
        return self._get("/instance-types", query={"currency": currency})

    def list_availability(self):
        return self._get("/instance-availability")

    def list_locations(self):
        return self._get("/locations")

    def list_ssh_keys(self):
        return self._get("/sshkeys")

    def resolve_ssh_key_ids(self, name):
        keys = self.list_ssh_keys() or []
        ids = [k.get("id") for k in keys if k.get("name") == name]
        if not ids:
            available = sorted(k.get("name", "") for k in keys)
            raise VerdaError(f"ssh key '{name}' not found; available: {available}")
        return ids

    def cheapest_candidates(self, image_slug, is_spot):
        """Cheapest-first deployable (instance_type, location) candidates.

        price = spot_price when is_spot and spot_price is a positive number, else
        price_per_hour. A type is kept only if its supported_os is empty (all) or
        contains image_slug. Types with no usable price, or absent from
        /instance-types, are dropped. Returns [{instance_type, location_code,
        price, spot}] sorted ascending by (price, type, location).
        """
        by_code = {}
        for it in self.list_instance_types() or []:
            code = it.get("instance_type")
            if code:
                by_code[code] = it
        out = []
        for loc in self.list_availability() or []:
            lc = loc.get("location_code")
            for code in loc.get("availabilities", []) or []:
                it = by_code.get(code)
                if not it:
                    continue
                supported = it.get("supported_os") or []
                if supported and image_slug not in supported:
                    continue
                price, spot = None, False
                if is_spot:
                    sp = _to_float(it.get("spot_price"))
                    if sp is not None and sp > 0:
                        price, spot = sp, True
                if price is None:
                    price = _to_float(it.get("price_per_hour"))
                if price is None:
                    continue
                out.append({
                    "instance_type": code,
                    "location_code": lc,
                    "price": price,
                    "spot": spot,
                })
        out.sort(key=lambda c: (c["price"], c["instance_type"], c["location_code"]))
        return out

    # --- instances ----------------------------------------------------------
    def list_instances(self):
        return self._get("/instances") or []

    def find_by_hostname(self, hostname):
        for i in self.list_instances():
            if i.get("hostname") == hostname and i.get("status") != "deleted":
                return i
        return None

    def create_instance(self, body):
        """POST /instances. Returns the new instance id (API returns it as text).

        Raises CapacityError on 503 service_unavailable so callers can fall back
        to the next candidate.
        """
        status, data = self._request("POST", "/instances", body=body)
        self._raise_for_status(status, data)
        return data

    def instance_action(self, action, instance_id, volume_ids=None):
        """PUT /instances. id is sent as a list (matches the Verda SDK).

        For a keep-volume delete pass volume_ids=[] - omitting it DELETES the OS
        volume. volume_ids is only included in the body when explicitly provided.
        """
        body = {"id": [instance_id], "action": action}
        if volume_ids is not None:
            body["volume_ids"] = volume_ids
        status, data = self._request("PUT", "/instances", body=body)
        self._raise_for_status(status, data)
        return data

    # --- volumes ------------------------------------------------------------
    def list_volumes(self):
        return self._get("/volumes") or []

    def find_volume(self, volume_id):
        for v in self.list_volumes():
            if v.get("id") == volume_id:
                return v
        return None

    def volume_detach(self, volume_id):
        """PUT /volumes {id:[...], action:'detach'}. Instance must be offline."""
        status, data = self._request(
            "PUT", "/volumes", body={"id": [volume_id], "action": "detach"}
        )
        self._raise_for_status(status, data)
        return data

    def volume_attach(self, volume_id, instance_id):
        """PUT /volumes {id:[...], action:'attach', instance_id}.

        The instance must be OFFLINE, same as detach. To give a volume to an
        instance being created, pass existing_volumes in the create body instead
        - that is the only path that works without a stop/start.
        """
        status, data = self._request(
            "PUT", "/volumes",
            body={"id": [volume_id], "action": "attach", "instance_id": instance_id},
        )
        self._raise_for_status(status, data)
        return data

    def resolve_volume(self, name, location=None):
        """The id of a volume by name, in a location if given. A template's identity is its
        name: every copy shares it and they are interchangeable, so a detached copy is
        preferred and any will do."""
        volumes = self.list_volumes()
        found = [v for v in volumes if v.get("name") == name
                 and (location is None or v.get("location") == location)]
        if not found:
            available = sorted({v.get("name", "") for v in volumes})
            raise VerdaError("volume '{}' not found{}; available: {}".format(
                name, f" in {location}" if location else "", available))
        found.sort(key=lambda v: bool(v.get("instance_id")))
        return found[0]["id"]

    def list_shares(self):
        """The volumes that are NFS shares. No /shares endpoint exists."""
        return [v for v in self.list_volumes()
                if v.get("type") == SHARE_VOLUME_TYPE]

    # --- startup scripts ----------------------------------------------------
    def create_startup_script(self, name, script):
        """POST /scripts {name, script} -> the new id, returned as bare text."""
        status, data = self._request(
            "POST", "/scripts", body={"name": name, "script": script}
        )
        self._raise_for_status(status, data)
        return data


def _to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Provisioning orchestration (thin library/ modules delegate here so the logic
# is unit-testable without the AnsibleModule harness).
# ---------------------------------------------------------------------------

REGION_PLACEHOLDER = "{region}"


def resolve_volume_name(name, region):
    """Substitute the {region} placeholder in an os-volume name with the actual
    location_code. The golden-image builder passes a name template carrying
    {region} (the region is only known once autoselect picks a candidate); this
    fills it in so the volume is CREATED with the final name - no rename. Names
    without the placeholder (services: os-<hostname>) pass through unchanged, so
    this is builder-only in practice."""
    if name and region and REGION_PLACEHOLDER in name:
        return name.replace(REGION_PLACEHOLDER, region)
    return name


def build_create_body(params, image_id, ssh_key_ids):
    """Base create body shared by static + autoselect paths. instance_type and
    location_code are added per attempt. Field set of the
    role body."""
    osv = params["os_volume"]
    body = {
        "image": image_id,
        "ssh_key_ids": ssh_key_ids,
        "hostname": params["hostname"],
        "description": params.get("description", ""),
        "is_spot": bool(params.get("is_spot", False)),
        "os_volume": {"name": osv["name"], "size": int(osv["size"])},
    }
    if params.get("startup_script"):
        body["startup_script"] = params["startup_script"]
    dv = params.get("data_volume") or {}
    if int(dv.get("size", 0) or 0) > 0:
        body["volumes"] = [{
            "name": dv["name"],
            "size": int(dv["size"]),
            "type": dv.get("type", "NVMe"),
        }]
    return body


def _resolve_ssh_key_ids(client, params):
    ids = params.get("ssh_key_ids") or []
    if ids:
        return ids
    name = params.get("ssh_key_name")
    if name:
        return client.resolve_ssh_key_ids(name)
    raise VerdaError("no SSH key: set ssh_key_ids or ssh_key_name")


def _body_for(base_body, instance_type, location_code):
    """A per-attempt create body: pin instance_type + location_code, and resolve
    the {region} placeholder in the os-volume name to THIS attempt's location so
    the volume is created already correctly named (no post-create rename). The
    os_volume sub-dict is copied so base_body is never mutated across attempts."""
    body = dict(base_body, instance_type=instance_type, location_code=location_code)
    osv = dict(base_body["os_volume"])
    osv["name"] = resolve_volume_name(osv["name"], location_code)
    body["os_volume"] = osv
    return body


def _candidates(client, params, image_type):
    candidates = client.cheapest_candidates(image_type, bool(params.get("is_spot", False)))
    if not candidates:
        raise VerdaError(
            "autoselect found no available (type, location) supporting image "
            f"slug '{image_type}'; check /instance-availability and /instance-types"
        )
    return candidates


def _rows(params):
    """The site's candidates, first row preferred; empty for a placement of one combination."""
    return [(r["instance_type"], r["location"]) for r in params.get("candidates") or []]


def _volume_locations(client, params):
    """The locations of volumes the host's own names stand for. A volume that exists is where its
    data lies, whatever instance it was detached from, so an order stays there."""
    names = {params["os_volume"]["name"]}
    data = params.get("data_volume") or {}
    if int(data.get("size", 0) or 0) > 0:
        names.add(data["name"])
    names = {n for n in names if n and REGION_PLACEHOLDER not in n}
    return {v.get("location") for v in client.list_volumes() if v.get("name") in names}


def _not_theirs(lying):
    return f"not the location of the host's volumes ({', '.join(sorted(lying))})"


def _plan_rows(client, params):
    """Per row of the list, in the site's order: (type, location, taken, why), from reads
    alone. The row taken is the first the provider lists with capacity in a location the host's
    volumes allow; what the provider says now can change before the order."""
    lying = _volume_locations(client, params)
    known = {t.get("instance_type") for t in client.list_instance_types() or []}
    free = {loc.get("location_code"): set(loc.get("availabilities") or [])
            for loc in client.list_availability() or []}
    out, first = [], None
    for n, (itype, location) in enumerate(_rows(params), 1):
        if lying and location not in lying:
            why = _not_theirs(lying)
        elif itype not in known:
            why = "the provider does not list this type"
        elif itype not in free.get(location, ()):
            why = "no capacity now"
        elif first is None:
            first, why = n, "taken: the first row with capacity now"
        else:
            why = f"free now, not taken: row {first} is before it"
        out.append({"instance_type": itype, "location": location, "taken": first == n,
                    "why": why, "line": f"row {n}: {itype} in {location}: {why}"})
    return out


def _first_order(client, params, base_body, image_type):
    """The body of the first create a real run would send, from reads alone."""
    if params.get("candidates"):
        plan = _plan_rows(client, params)
        # None has capacity now: the order shown is the first row the volumes allow.
        row = next((r for r in plan if r["taken"]), None) or next(
            (r for r in plan if not r["why"].startswith("not the location")), None)
        if row is None:
            raise VerdaError("no candidate is in the location of the host's volumes; nothing "
                             f"is ordered: {_plan_text(plan)}")
        return _body_for(base_body, row["instance_type"], row["location"]), plan
    if params.get("instance_type") == "auto":
        first = _candidates(client, params, image_type)[0]
        return _body_for(base_body, first["instance_type"], first["location_code"]), None
    return _body_for(base_body, params["instance_type"], params["location"]), None


def _plan_text(plan):
    return "; ".join(r["line"] for r in plan)


def _create_from_rows(client, params, base_body):
    """Walk the site's rows in its order and take the first the provider accepts. A capacity
    refusal moves to the next row; any other error ends the run, since it is no reason to try
    another type. Nothing outside the rows is ever ordered. Returns the row taken and the rows
    passed with the provider's answer."""
    lying = _volume_locations(client, params)
    passed = []
    for n, (itype, location) in enumerate(_rows(params), 1):
        line = f"row {n}: {itype} in {location}"
        if lying and location not in lying:
            passed.append({"instance_type": itype, "location": location,
                           "line": f"{line}: passed, {_not_theirs(lying)}"})
            continue
        try:
            client.create_instance(_body_for(base_body, itype, location))
        except CapacityError as e:
            passed.append({"instance_type": itype, "location": location,
                           "line": f"{line}: passed, the provider answered: {e}"})
            continue
        return {"instance_type": itype, "location": location, "line": line}, passed
    raise VerdaError("no row could be ordered; nothing is ordered: "
                     + "; ".join(p["line"] for p in passed))


def _create_with_selection(client, params, base_body, image_type):
    """Create the instance. instance_type=='auto' walks cheapest_candidates and
    advances past CapacityError; an explicit type does a single attempt. Returns
    (new_id, chosen_location_code) so the caller can report the actual region."""
    if params.get("instance_type") == "auto":
        candidates = _candidates(client, params, image_type)
        max_attempts = int(params.get("autoselect_max_attempts", 8) or 8)
        last = None
        for cand in candidates[:max_attempts]:
            body = _body_for(base_body, cand["instance_type"], cand["location_code"])
            try:
                return client.create_instance(body), cand["location_code"]
            except CapacityError as e:
                last = e
                continue
        raise VerdaError(
            f"all {min(len(candidates), max_attempts)} attempted candidates returned 503 (no "
            f"capacity); retry later or raise autoselect_max_attempts (last: {last})"
        )
    body = _body_for(base_body, params["instance_type"], params["location"])
    return client.create_instance(body), params["location"]


def _facts(inst):
    os_vol = inst.get("os_volume_id")
    volume_ids = inst.get("volume_ids")
    if volume_ids is None:
        volume_ids = [os_vol] if os_vol else []
    return {
        "id": inst.get("id"),
        "ip": inst.get("ip"),
        "status": inst.get("status"),
        "hostname": inst.get("hostname"),
        "os_volume_id": os_vol,
        "volume_ids": volume_ids,
        "instance_type": inst.get("instance_type"),
        "location": inst.get("location"),
        # What the API says of the instance's script: the id of a stored one, null for an inline.
        "startup_script_id": inst.get("startup_script_id"),
    }


def _is_ready(inst):
    return bool(inst and inst.get("status") == "running" and inst.get("ip"))


def _wait_running(client, params, sleep=time.sleep):
    hostname = params["hostname"]
    if not params.get("wait", True):
        return client.find_by_hostname(hostname)
    retries = int(params.get("wait_retries", 60) or 60)
    delay = int(params.get("wait_delay", 10) or 10)
    inst = None
    for attempt in range(retries):
        inst = client.find_by_hostname(hostname)
        if _is_ready(inst):
            return inst
        if attempt < retries - 1:
            sleep(delay)
    raise VerdaError(
        f"instance '{hostname}' did not become running with an IP within {retries} tries"
    )


def _assert_os_volume(client, inst, params):
    # The template name may carry a {region} placeholder; the running instance's
    # location IS that region, so resolve against it before comparing.
    expected = resolve_volume_name(params["os_volume"]["name"], inst.get("location"))
    os_vol_id = inst.get("os_volume_id")
    vol = client.find_volume(os_vol_id) if os_vol_id else None
    actual = vol.get("name") if vol else None
    if not os_vol_id or actual != expected:
        raise VerdaError(
            f"{params['hostname']} os_volume_id={os_vol_id or 'none'} resolves to volume "
            f"'{actual or '?'}', expected '{expected}' - possible boot off the wrong/stock image "
            "or a stale detached volume"
        )


def ensure_present(client, params, check_mode=False, sleep=time.sleep):
    """Reuse-by-hostname else create. Starts an offline instance. Returns a
    result dict {changed, created, started, instance, image_id, image_type}; in
    check mode also `order` with no instance, `unready` with one not running."""
    result = {"changed": False, "created": False, "started": False,
              "instance": None, "image_id": None, "image_type": None,
              "os_volume_name": None}

    image_id = params.get("image")
    image_type = params.get("image_type")
    result["image_id"] = image_id
    result["image_type"] = image_type

    existing = client.find_by_hostname(params["hostname"])
    if existing:
        # An instance that exists stays where it is, whatever the list says now; a model and a
        # provider that disagree are said, never moved.
        if _rows(params) and (existing.get("instance_type"), existing.get("location")) not in \
                _rows(params):
            result["outside_candidates"] = {"instance_type": existing.get("instance_type"),
                                            "location": existing.get("location")}
        if existing.get("status") != "running" and params.get("start", True):
            if not check_mode:
                client.instance_action("start", existing["id"])
            result["changed"] = True
            result["started"] = True
    else:
        if not params.get("create", True):
            raise VerdaError(f"instance '{params['hostname']}' not found and create is disabled")
        # Resolve the image only when actually creating. Reuse and the teardown
        # offline-poll (create=false) pass no image and must never resolve.
        if not image_id:
            info = client.resolve_image(name=params.get("image_name"),
                                        image_type=params.get("image_type"))
            image_id, image_type = info["id"], info["image_type"]
            result["image_id"] = image_id
            result["image_type"] = image_type
        ssh_ids = _resolve_ssh_key_ids(client, params)
        base_body = build_create_body(params, image_id, ssh_ids)
        if check_mode:
            result["changed"] = True
            result["instance"] = {"hostname": params["hostname"], "status": "ordered"}
            result["order"], plan = _first_order(client, params, base_body, image_type)
            # The order is shown, the script never: only that there is one.
            if "startup_script" in result["order"]:
                result["order"]["startup_script"] = True
            if plan is not None:
                result["rows"] = plan
            return result
        if _rows(params):
            result["taken"], result["passed"] = _create_from_rows(client, params, base_body)
        else:
            _create_with_selection(client, params, base_body, image_type)
        result["changed"] = True
        result["created"] = True

    # A check run starts nothing, so a wait would not change what it reads.
    inst = existing if check_mode else _wait_running(client, params, sleep=sleep)
    if check_mode and not _is_ready(inst):
        result["unready"] = True
    if inst:
        # Assert the freshly-minted volume NAME on the CREATE path only. A reused
        # builder booted the volume named at its ORIGINAL bake time, which never
        # matches this run's regenerated timestamp; asserting there would fail a
        # non-destructive re-run and trip the caller's failure-cleanup on a
        # deliberately-preserved golden volume. On create the name is fresh, so
        # the assert still guards against booting a stock/unvetted image.
        if params.get("assert_os_volume") and result["created"]:
            _assert_os_volume(client, inst, params)
        result["instance"] = _facts(inst)
        # Report the FINAL os-volume name (with {region} resolved to the actual
        # location) so callers can print/consume it without re-deriving it.
        osv = params.get("os_volume") or {}
        if osv.get("name"):
            result["os_volume_name"] = resolve_volume_name(osv["name"], inst.get("location"))
    return result


def ensure_shutdown(client, params, check_mode=False):
    """Builder-teardown power-off: API-enforced, re-issued by the caller.

    Finds the instance by hostname; a missing instance is a no-op success (the
    builder is already gone). If found and not already offline/stopped, issues a
    hypervisor-level shutdown (client.instance_action('shutdown', ...) - idempotent
    at the API, so a repeat while shutting down is harmless), then re-fetches so
    the returned status is CURRENT. Does NOT loop/wait internally: the playbook's
    retries/until drives the re-issue cadence, so every poll re-sends the shutdown
    until the instance reports offline - independent of the flaky in-guest poweroff.

    Needs no image/create/os_volume params (find-only path); never resolves an
    image. Returns {changed, instance} with fresh facts.
    """
    inst = client.find_by_hostname(params["hostname"])
    result = {"changed": False, "instance": None}
    if not inst:
        return result
    if inst.get("status") not in ("offline", "stopped"):
        if not check_mode:
            client.instance_action("shutdown", inst["id"])
            inst = client.find_by_hostname(params["hostname"]) or inst
        result["changed"] = True
    result["instance"] = _facts(inst)
    return result


def _attached_volume_ids(client, inst):
    """All volume ids attached to the instance (OS + any data volumes). Best
    effort - falls back to the instance's os_volume_id if /volumes is unreadable."""
    ids = []
    try:
        for v in client.list_volumes():
            if v.get("instance_id") == inst.get("id") and v.get("id"):
                if v["id"] not in ids:
                    ids.append(v["id"])
    except VerdaError:
        pass
    os_id = inst.get("os_volume_id")
    if os_id and os_id not in ids:
        ids.append(os_id)
    return ids


def ensure_absent(client, params, check_mode=False):
    """Failure cleanup: delete the instance AND all of its volumes (OS + data).

    Passing every attached volume id in volume_ids makes the delete DELETE them
    (an empty list would keep them, an omitted list would keep data volumes) - so
    nothing lingers. Idempotent: a missing instance is a no-op success. This is
    the OPPOSITE of ensure_absent_keep_volume (which preserves the golden volume).
    """
    inst = client.find_by_hostname(params["hostname"])
    result = {"changed": False, "instance": None, "deleted": False,
              "deleted_volume_ids": []}
    if not inst:
        return result
    result["instance"] = _facts(inst)
    vol_ids = _attached_volume_ids(client, inst)
    result["deleted_volume_ids"] = vol_ids
    if check_mode:
        result["changed"] = True
        return result
    # Best-effort shutdown first in case delete requires offline; a shutdown
    # failure must not abort the cleanup itself.
    if inst.get("status") == "running":
        try:
            client.instance_action("shutdown", inst["id"])
        except VerdaError:
            pass
    client.instance_action("delete", inst["id"], volume_ids=vol_ids)
    result["changed"] = True
    result["deleted"] = True
    return result


def ensure_absent_keep_volume(client, params, check_mode=False):
    """Builder teardown: DETACH the OS volume FIRST, then delete the instance
    with volume_ids:[] (keep all volumes). If detach fails, the instance is NOT
    deleted - the golden volume is never left dangling by a half-done teardown.
    Refuses to act on a running instance."""
    inst = client.find_by_hostname(params["hostname"])
    result = {"changed": False, "instance": None, "kept_volume_id": None,
              "deleted": False}
    if not inst:
        return result
    result["instance"] = _facts(inst)
    if inst.get("status") == "running":
        raise VerdaError(
            f"refuse to teardown running instance '{params['hostname']}'; shut it down first")
    os_vol = inst.get("os_volume_id")
    if not os_vol:
        raise VerdaError(
            f"instance '{params['hostname']}' has no os_volume_id; refusing a blind delete")
    result["kept_volume_id"] = os_vol
    if check_mode:
        result["changed"] = True
        return result
    # Detach first. Any failure raises here, BEFORE the delete, leaving the
    # instance + volume intact.
    client.volume_detach(os_vol)
    client.instance_action("delete", inst["id"], volume_ids=[])
    result["changed"] = True
    result["deleted"] = True
    return result
