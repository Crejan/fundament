import pytest
from cloud_router import Router, make_client, verda

RUNNING = {"id": "inst-new", "hostname": "builder", "status": "running",
           "ip": "192.0.2.4", "os_volume_id": "vol-os", "instance_type": "A",
           "location": "eu-1"}

AUTO_PARAMS = dict(
    hostname="builder",
    image="img-id", image_type="slug",     # pre-resolved -> no /images call
    ssh_key_ids=["k1"],
    is_spot=True,
    instance_type="auto",
    autoselect_max_attempts=8,
    os_volume={"name": "os-builder", "size": 100},
    wait=False,                             # no readiness sleep in tests
)


def _catalog_routes():
    return {
        ("GET", "/instance-types"):
            [(200, [{"instance_type": "A", "price_per_hour": 1.0, "spot_price": 0.5,
                     "supported_os": []},
                    {"instance_type": "B", "price_per_hour": 2.0, "spot_price": 0.9,
                     "supported_os": []}])],
        ("GET", "/instance-availability"):
            [(200, [{"location_code": "eu-1", "availabilities": ["A", "B"]}])],
    }


def test_create_fallback_advances_past_503_then_succeeds():
    routes = _catalog_routes()
    # not-found first, then the created running instance for the wait-lookup.
    routes[("GET", "/instances")] = [(200, []), (200, [RUNNING])]
    # A (cheapest) 503, B succeeds.
    routes[("POST", "/instances")] = [
        (503, {"code": "service_unavailable", "message": "no capacity"}),
        (200, "inst-new"),
    ]
    r = Router(routes)
    result = verda.ensure_present(make_client(r), dict(AUTO_PARAMS))
    assert result["created"] is True and result["changed"] is True
    assert result["instance"]["id"] == "inst-new"
    # Two POSTs: the 503 candidate then the successful one.
    posts = [c for c in r.calls if c[:2] == ("POST", "/instances")]
    assert len(posts) == 2
    assert posts[0][2]["instance_type"] == "A"    # cheapest first
    assert posts[1][2]["instance_type"] == "B"
    # Create body carries the frozen field set.
    assert posts[1][2]["os_volume"] == {"name": "os-builder", "size": 100}
    assert posts[1][2]["is_spot"] is True


def test_create_all_503_raises():
    routes = _catalog_routes()
    routes[("GET", "/instances")] = [(200, [])]
    routes[("POST", "/instances")] = [
        (503, {"code": "service_unavailable", "message": "no capacity"}),
        (503, {"code": "service_unavailable", "message": "no capacity"}),
    ]
    r = Router(routes)
    with pytest.raises(verda.VerdaError) as exc:
        verda.ensure_present(make_client(r), dict(AUTO_PARAMS))
    assert "no capacity" in str(exc.value)


def test_start_if_offline():
    offline = dict(RUNNING, status="offline", ip=None)
    r = Router({("GET", "/instances"): [(200, [offline]), (200, [RUNNING])],
                ("PUT", "/instances"): (200, None)})
    params = dict(hostname="builder", image="img-id", image_type="slug",
                  instance_type="A", location="eu-1",
                  os_volume={"name": "os-builder", "size": 100}, wait=False)
    result = verda.ensure_present(make_client(r), params)
    assert result["started"] is True and result["changed"] is True
    puts = [c for c in r.calls if c[:2] == ("PUT", "/instances")]
    assert puts and puts[0][2] == {"id": ["inst-new"], "action": "start"}


def test_running_instance_is_noop():
    r = Router({("GET", "/instances"): [(200, [RUNNING]), (200, [RUNNING])]})
    params = dict(hostname="builder", image="img-id", image_type="slug",
                  instance_type="A", location="eu-1",
                  os_volume={"name": "os-builder", "size": 100}, wait=False)
    result = verda.ensure_present(make_client(r), params)
    assert result["changed"] is False and result["started"] is False
    assert not [c for c in r.calls if c[0] == "PUT"]


# --- os-volume assert is CREATE-path only (non-destructive re-run) ----------

def test_reuse_does_not_assert_os_volume_name():
    # A prior default (teardown=false) run left the builder OFFLINE with a golden
    # volume named at ITS bake time. A second default run finds+reuses it but
    # regenerates the expected template name with a NEW timestamp. Asserting the
    # name here would raise VerdaError -> the play-1 rescue deletes the preserved
    # golden volume. Reuse must NOT assert, so the re-run stays non-destructive.
    offline = {"id": "inst-1", "hostname": "builder", "status": "offline",
               "ip": None, "os_volume_id": "vol-old", "location": "eu-1"}
    running = dict(offline, status="running", ip="192.0.2.4")
    r = Router({("GET", "/instances"): [(200, [offline]), (200, [running])],
                ("PUT", "/instances"): (200, None)})   # start only
    params = dict(
        hostname="builder", start=True, wait=False, assert_os_volume=True,
        os_volume={"name": "_T_24.04_CUDA-13.0_{region}_2026-07-17-12-00",
                   "size": 100},
    )
    result = verda.ensure_present(make_client(r), params)
    assert result["started"] is True and result["created"] is False
    # The name assert never ran => no /volumes lookup, and only the start PUT.
    assert ("GET", "/volumes") not in r.paths()
    puts = [c for c in r.calls if c[0] == "PUT"]
    assert puts and puts[0][2] == {"id": ["inst-1"], "action": "start"}


def test_create_path_still_asserts_wrong_volume():
    # Create-path safety preserved: a freshly-created builder that booted a volume
    # NOT matching the minted template name is rejected (drift to a stock image).
    created = {"id": "inst-new", "hostname": "builder", "status": "running",
               "ip": "192.0.2.4", "os_volume_id": "vol-os", "location": "eu-1"}
    routes = _catalog_routes()
    routes[("GET", "/instances")] = [(200, []), (200, [created])]
    routes[("POST", "/instances")] = [(200, "inst-new")]
    routes[("GET", "/volumes")] = [(200, [{"id": "vol-os", "name": "stock-ubuntu"}])]
    params = dict(
        AUTO_PARAMS,
        assert_os_volume=True,
        os_volume={"name": "_T_24.04_CUDA-13.0_{region}_2026-07-17-12-00",
                   "size": 100},
    )
    with pytest.raises(verda.VerdaError) as exc:
        verda.ensure_present(make_client(Router(routes)), params)
    assert "boot off the wrong/stock image" in str(exc.value)


def test_create_path_assert_passes_on_matching_volume():
    # Happy create path: the booted volume name matches the minted template name
    # (with {region} resolved to the actual location) -> no raise.
    created = {"id": "inst-new", "hostname": "builder", "status": "running",
               "ip": "192.0.2.4", "os_volume_id": "vol-os", "location": "eu-1"}
    routes = _catalog_routes()
    routes[("GET", "/instances")] = [(200, []), (200, [created])]
    routes[("POST", "/instances")] = [(200, "inst-new")]
    routes[("GET", "/volumes")] = [
        (200, [{"id": "vol-os",
                "name": "_T_24.04_CUDA-13.0_eu-1_2026-07-17-12-00"}])]
    params = dict(
        AUTO_PARAMS,
        assert_os_volume=True,
        os_volume={"name": "_T_24.04_CUDA-13.0_{region}_2026-07-17-12-00",
                   "size": 100},
    )
    result = verda.ensure_present(make_client(Router(routes)), params)
    assert result["created"] is True and result["instance"]["id"] == "inst-new"


# --- teardown: API-enforced shutdown, re-issued on every poll --------------

def test_shutdown_issues_action_when_running():
    running = {"id": "inst-1", "hostname": "builder", "status": "running",
               "os_volume_id": "vol-os"}
    offline = dict(running, status="offline")
    # find -> running; issue shutdown; re-fetch -> offline (current status).
    r = Router({("GET", "/instances"): [(200, [running]), (200, [offline])],
                ("PUT", "/instances"): (200, None)})
    result = verda.ensure_shutdown(make_client(r), {"hostname": "builder"})
    assert result["changed"] is True
    assert result["instance"]["status"] == "offline"      # freshly re-fetched
    puts = [c for c in r.calls if c[0] == "PUT"]
    assert puts and puts[0][2] == {"id": ["inst-1"], "action": "shutdown"}


def test_shutdown_reissues_on_each_call_while_running():
    # Still running after the first shutdown -> the caller's `until` loops and the
    # next module invocation re-sends the shutdown. One call == one re-issue.
    running = {"id": "inst-1", "hostname": "builder", "status": "running",
               "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [running]),   # always still running
                ("PUT", "/instances"): (200, None)})
    for _ in range(3):
        result = verda.ensure_shutdown(make_client(r), {"hostname": "builder"})
        assert result["changed"] is True
        assert result["instance"]["status"] == "running"   # not offline yet
    puts = [c for c in r.calls if c[0] == "PUT"]
    assert len(puts) == 3                                   # re-issued every poll
    assert all(p[2] == {"id": ["inst-1"], "action": "shutdown"} for p in puts)


def test_shutdown_noop_when_already_offline():
    offline = {"id": "inst-1", "hostname": "builder", "status": "offline",
               "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [offline])})
    result = verda.ensure_shutdown(make_client(r), {"hostname": "builder"})
    assert result["changed"] is False
    assert result["instance"]["status"] == "offline"
    assert not [c for c in r.calls if c[0] == "PUT"]        # no shutdown sent


def test_shutdown_noop_when_stopped():
    stopped = {"id": "inst-1", "hostname": "builder", "status": "stopped",
               "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [stopped])})
    result = verda.ensure_shutdown(make_client(r), {"hostname": "builder"})
    assert result["changed"] is False
    assert not [c for c in r.calls if c[0] == "PUT"]


def test_shutdown_noop_when_instance_absent():
    r = Router({("GET", "/instances"): (200, [])})
    result = verda.ensure_shutdown(make_client(r), {"hostname": "builder"})
    assert result["changed"] is False and result["instance"] is None
    assert not [c for c in r.calls if c[0] == "PUT"]


def test_shutdown_checkmode_does_not_issue_action():
    running = {"id": "inst-1", "hostname": "builder", "status": "running",
               "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [running])})
    result = verda.ensure_shutdown(make_client(r), {"hostname": "builder"},
                                   check_mode=True)
    assert result["changed"] is True                       # would change
    assert not [c for c in r.calls if c[0] == "PUT"]        # but sends nothing


# --- teardown: detach FIRST, then delete keeping the volume ----------------

def test_absent_keep_volume_detaches_then_deletes_empty_list():
    inst = {"id": "inst-1", "hostname": "builder", "status": "offline",
            "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [inst]),
                ("PUT", "/volumes"): (200, None),
                ("PUT", "/instances"): (200, None)})
    result = verda.ensure_absent_keep_volume(make_client(r), {"hostname": "builder"})
    assert result["deleted"] is True and result["kept_volume_id"] == "vol-os"
    # Order: list -> detach volume -> delete instance with volume_ids [].
    seq = [c for c in r.calls if c[0] == "PUT"]
    assert seq[0] == ("PUT", "/volumes", {"id": ["vol-os"], "action": "detach"})
    assert seq[1] == ("PUT", "/instances",
                      {"id": ["inst-1"], "action": "delete", "volume_ids": []})


def test_absent_keep_volume_does_not_delete_if_detach_fails():
    inst = {"id": "inst-1", "hostname": "builder", "status": "offline",
            "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [inst]),
                ("PUT", "/volumes"): (500, {"code": "server_error", "message": "boom"})})
    with pytest.raises(verda.VerdaError):
        verda.ensure_absent_keep_volume(make_client(r), {"hostname": "builder"})
    # The delete must NOT have been attempted.
    assert ("PUT", "/instances") not in r.paths()


def test_absent_keep_volume_refuses_running_instance():
    inst = {"id": "inst-1", "hostname": "builder", "status": "running",
            "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [inst])})
    with pytest.raises(verda.VerdaError):
        verda.ensure_absent_keep_volume(make_client(r), {"hostname": "builder"})
    assert not [c for c in r.calls if c[0] == "PUT"]


def test_absent_keep_volume_missing_instance_is_noop():
    r = Router({("GET", "/instances"): (200, [])})
    result = verda.ensure_absent_keep_volume(make_client(r), {"hostname": "builder"})
    assert result["changed"] is False and result["deleted"] is False


# --- failure cleanup: delete the instance AND its volumes ------------------

def test_absent_deletes_instance_and_os_volume():
    inst = {"id": "inst-1", "hostname": "builder", "status": "offline",
            "os_volume_id": "vol-os"}
    vols = [{"id": "vol-os", "instance_id": "inst-1", "is_os_volume": True},
            {"id": "vol-data", "instance_id": "inst-1", "is_os_volume": False},
            {"id": "vol-other", "instance_id": "someone-else"}]
    r = Router({("GET", "/instances"): (200, [inst]),
                ("GET", "/volumes"): (200, vols),
                ("PUT", "/instances"): (200, None)})
    result = verda.ensure_absent(make_client(r), {"hostname": "builder"})
    assert result["deleted"] is True
    method, path, body = [c for c in r.calls if c[0] == "PUT"][-1]
    assert (method, path) == ("PUT", "/instances")
    assert body["action"] == "delete" and body["id"] == ["inst-1"]
    # The OS volume (and the data volume) are in volume_ids => the delete removes
    # them too; the unrelated volume is not touched.
    assert "vol-os" in body["volume_ids"] and "vol-data" in body["volume_ids"]
    assert "vol-other" not in body["volume_ids"]


def test_absent_shuts_down_running_instance_before_delete():
    inst = {"id": "inst-1", "hostname": "builder", "status": "running",
            "os_volume_id": "vol-os"}
    r = Router({("GET", "/instances"): (200, [inst]),
                ("GET", "/volumes"): (200, [{"id": "vol-os", "instance_id": "inst-1"}]),
                ("PUT", "/instances"): [(200, None), (200, None)]})
    verda.ensure_absent(make_client(r), {"hostname": "builder"})
    puts = [c[2] for c in r.calls if c[0] == "PUT"]
    assert puts[0]["action"] == "shutdown"        # offline-first, best effort
    assert puts[1]["action"] == "delete"


def test_absent_missing_instance_is_noop():
    r = Router({("GET", "/instances"): (200, [])})
    result = verda.ensure_absent(make_client(r), {"hostname": "builder"})
    assert result["changed"] is False and result["deleted"] is False
    assert not [c for c in r.calls if c[0] == "PUT"]
