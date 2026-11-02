import pytest
from cloud_router import Router, make_client, verda

# --- resolve_image ---------------------------------------------------------

IMAGES = [
    {"id": "i-ubuntu", "name": "Ubuntu 24.04", "image_type": "ubuntu-24.04"},
    {"id": "i-cuda", "name": "Ubuntu 24.04 + CUDA 13.0 Open",
     "image_type": "ubuntu-24.04-cuda-13.0-open"},
]


def test_resolve_image_found_by_name():
    r = Router({("GET", "/images"): (200, IMAGES)})
    c = make_client(r)
    info = c.resolve_image(name="Ubuntu 24.04 + CUDA 13.0 Open")
    assert info == {"id": "i-cuda", "image_type": "ubuntu-24.04-cuda-13.0-open"}


def test_resolve_image_found_by_type():
    r = Router({("GET", "/images"): (200, IMAGES)})
    c = make_client(r)
    info = c.resolve_image(image_type="ubuntu-24.04")
    assert info["id"] == "i-ubuntu"


def test_resolve_image_not_found_lists_available():
    r = Router({("GET", "/images"): (200, IMAGES)})
    c = make_client(r)
    with pytest.raises(verda.VerdaError) as exc:
        c.resolve_image(name="No Such Image")
    msg = str(exc.value)
    assert "not found; available:" in msg
    assert "Ubuntu 24.04" in msg          # the helpful list is present
    assert "No Such Image" in msg


# --- cheapest_candidates ---------------------------------------------------

TYPES = [
    {"instance_type": "A", "price_per_hour": 2.0, "spot_price": 0.5, "supported_os": []},
    {"instance_type": "B", "price_per_hour": 1.0, "spot_price": 0.0, "supported_os": ["slug"]},
    {"instance_type": "C", "price_per_hour": 3.0, "spot_price": 1.0, "supported_os": ["other"]},
]
AVAIL = [
    {"location_code": "eu-1", "availabilities": ["A", "B", "Z"]},  # Z absent from catalog
    {"location_code": "eu-2", "availabilities": ["C"]},            # C: supported_os excludes slug
]


def _catalog_client():
    return make_client(Router({
        ("GET", "/instance-types"): (200, TYPES),
        ("GET", "/instance-availability"): (200, AVAIL),
    }))


def test_cheapest_candidates_spot_ranking_and_filters():
    cands = _catalog_client().cheapest_candidates("slug", is_spot=True)
    # C filtered (supported_os), Z dropped (absent from /instance-types).
    assert [(c["instance_type"], c["location_code"]) for c in cands] == [
        ("A", "eu-1"), ("B", "eu-1")]
    # A takes its positive spot_price (0.5); B falls back to price_per_hour (1.0).
    assert cands[0]["price"] == 0.5 and cands[0]["spot"] is True
    assert cands[1]["price"] == 1.0 and cands[1]["spot"] is False


def test_cheapest_candidates_ondemand_pricing():
    cands = _catalog_client().cheapest_candidates("slug", is_spot=False)
    # On demand: B (1.0) beats A (2.0); no spot pricing considered.
    assert [c["instance_type"] for c in cands] == ["B", "A"]
    assert all(c["spot"] is False for c in cands)


def test_cheapest_candidates_absent_catalog_code_excluded():
    cands = _catalog_client().cheapest_candidates("slug", is_spot=True)
    assert "Z" not in [c["instance_type"] for c in cands]


# --- capacity error surfacing ----------------------------------------------

def test_create_instance_503_raises_capacity_error():
    r = Router({("POST", "/instances"):
                (503, {"code": "service_unavailable", "message": "no capacity"})})
    c = make_client(r)
    with pytest.raises(verda.CapacityError):
        c.create_instance({"hostname": "x"})


def test_instance_action_delete_keep_volume_sends_empty_list():
    r = Router({("PUT", "/instances"): (200, None)})
    c = make_client(r)
    c.instance_action("delete", "inst-1", volume_ids=[])
    method, path, body = r.calls[-1]
    assert (method, path) == ("PUT", "/instances")
    assert body == {"id": ["inst-1"], "action": "delete", "volume_ids": []}


def test_instance_action_start_omits_volume_ids():
    r = Router({("PUT", "/instances"): (200, None)})
    c = make_client(r)
    c.instance_action("start", "inst-1")
    assert r.calls[-1][2] == {"id": ["inst-1"], "action": "start"}


def test_volume_detach_shape():
    r = Router({("PUT", "/volumes"): (200, None)})
    c = make_client(r)
    c.volume_detach("vol-1")
    assert r.calls[-1] == ("PUT", "/volumes", {"id": ["vol-1"], "action": "detach"})


def test_volume_attach_shape():
    r = Router({("PUT", "/volumes"): (200, None)})
    c = make_client(r)
    c.volume_attach("vol-1", "inst-1")
    assert r.calls[-1] == ("PUT", "/volumes", {
        "id": ["vol-1"], "action": "attach", "instance_id": "inst-1"})


def test_create_startup_script_returns_the_bare_id():
    r = Router({("POST", "/scripts"): (200, "script-1")})
    c = make_client(r)
    assert c.create_startup_script("job-1", "#!/bin/sh\n") == "script-1"
    assert r.calls[-1] == ("POST", "/scripts",
                           {"name": "job-1", "script": "#!/bin/sh\n"})


def test_list_shares_filters_the_volume_listing_by_type():
    r = Router({("GET", "/volumes"): (200, [
        {"id": "v-1", "type": "NVMe"},
        {"id": "v-2", "type": verda.SHARE_VOLUME_TYPE, "pseudo_path": "/x/y"},
    ])})
    assert [v["id"] for v in make_client(r).list_shares()] == ["v-2"]
