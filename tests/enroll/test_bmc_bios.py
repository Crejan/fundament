import io
import json

"""BIOS convergence over Redfish: pins the AMI write path verified on a real board."""
import urllib.error

import pytest
from collection_loader import init_collections

init_collections()

from ansible_collections.fundament.enroll.plugins.module_utils.bmc_bios import (  # noqa: E402
    BiosError,
    converge,
)

SYSTEM = "/redfish/v1/Systems/Self"
BIOS = SYSTEM + "/Bios"
SD = BIOS + "/SD"
REGISTRY = [
    {"AttributeName": "TER001", "DisplayName": "Console Redirection", "Type": "Boolean", "ReadOnly": False},
    {"AttributeName": "TER012", "DisplayName": "Terminal Type", "Type": "Enumeration", "ReadOnly": False,
     "Value": [{"ValueName": v} for v in ("VT100", "VT100Plus", "VT-UTF8", "ANSI")]},
    {"AttributeName": "SECB001", "DisplayName": "Secure Boot", "Type": "Enumeration", "ReadOnly": False,
     "Value": [{"ValueName": "Disabled"}, {"ValueName": "Enabled"}]},
    {"AttributeName": "TIM001", "DisplayName": "Timeout", "Type": "Integer", "ReadOnly": False,
     "LowerBound": 0, "UpperBound": 65535},
    {"AttributeName": "RO001", "DisplayName": "BIOS Version", "Type": "String", "ReadOnly": True},
]
CURRENT = {"TER001": False, "TER012": "VT100Plus", "SECB001": "Disabled", "TIM001": 5, "RO001": "R22"}
DESIRED = {"TER001": True, "TER012": "VT-UTF8", "SECB001": "Enabled"}


ACTION = BIOS + "/Actions/Bios.ChangePassword"
ACTION_INFO = BIOS + "/ChangePasswordActionInfo"
SECRET = "Bi0s-s3cret"


class FakeRedfish:
    def __init__(self, sd=None, sd_etag=None, current=CURRENT, power="LastState", settings_link=False,
                 bios_password=None, password_names=None, unknown_name=False):
        self.sd, self.sd_etag, self.current, self.power = sd, sd_etag, dict(current), power
        self.settings_link, self.patches, self.posts = settings_link, [], []
        self.bios_password, self.password_names, self.unknown_name = bios_password, password_names, unknown_name

    def system(self):
        return SYSTEM, {"Bios": {"@odata.id": BIOS}, "PowerRestorePolicy": self.power}, 'W/"sys"'

    def get(self, path):
        if path == "/redfish/v1/Registries":
            return {"Members": [{"@odata.id": "/redfish/v1/Registries/Base.1.0.0"},
                                {"@odata.id": "/redfish/v1/Registries/BiosAttributeRegistry"}]}
        if path == "/redfish/v1/Registries/BiosAttributeRegistry":
            return {"Location": [{"Uri": "/redfish/v1/Registries/BiosAttributeRegistry.json"}]}
        if path == "/redfish/v1/Registries/BiosAttributeRegistry.json":
            return {"RegistryEntries": {"Attributes": REGISTRY}}
        if path == ACTION_INFO:
            # The MC13 lists the parameters without AllowableValues; a fake with names is the other kind of BMC.
            name = {"Name": "PasswordName"}
            if self.password_names:
                name["AllowableValues"] = list(self.password_names)
            return {"Parameters": [name, {"Name": "OldPassword"}, {"Name": "NewPassword"}]}
        raise AssertionError("unexpected GET " + path)

    def read(self, path):
        if path == BIOS:
            body = {"AttributeRegistry": "BiosAttributeRegistry", "Attributes": self.current,
                    "Actions": {"#Bios.ChangePassword": {"target": ACTION, "@Redfish.ActionInfo": ACTION_INFO}}}
            if self.settings_link:
                body["@Redfish.Settings"] = {"SettingsObject": {"@odata.id": SD}}
            return body, 'W/"bios"'
        if path == SYSTEM:
            self.system_reads = getattr(self, "system_reads", 0) + 1
            return {"PowerRestorePolicy": self.power}, 'W/"sys-fresh"'
        if path == SD:
            return (self.sd, self.sd_etag) if self.sd is not None else (None, None)
        raise AssertionError("unexpected read " + path)

    def post(self, path, body):
        """The BIOS takes the change when OldPassword matches the one set ('' on a fresh board)."""
        assert path == ACTION
        self.posts.append(body)
        if self.unknown_name:
            err = {"error": {"code": "Base.1.12.ActionParameterUnknown"}}
            raise urllib.error.HTTPError(path, 400, "Bad Request", {}, io.BytesIO(json.dumps(err).encode()))
        if body["OldPassword"] != (self.bios_password or ""):
            raise urllib.error.HTTPError(path, 400, "Bad Request", {}, None)
        self.bios_password = body["NewPassword"]
        return {}

    def patch(self, path, body, if_match=None, if_none_match=None):
        self.patches.append((path, body, if_match, if_none_match))
        return {}


def test_a_fresh_bmc_gets_if_none_match_with_the_bios_etag():
    rf = FakeRedfish()
    result = converge(rf, DESIRED)
    assert rf.patches == [(SD, {"Attributes": DESIRED}, None, 'W/"bios"')]
    assert result["changed"] and result["reboot_required"] and result["pending"] == DESIRED
    assert result["diff"]["before"] == {"TER001": False, "TER012": "VT100Plus", "SECB001": "Disabled"}


def test_an_existing_sd_gets_if_match_with_its_own_etag():
    rf = FakeRedfish(sd={"@odata.id": SD}, sd_etag='W/"sd"', settings_link=True)
    converge(rf, DESIRED)
    assert rf.patches == [(SD, {"Attributes": DESIRED}, 'W/"sd"', None)]


def test_only_the_differing_attributes_are_sent():
    rf = FakeRedfish(current=dict(CURRENT, TER001=True))
    result = converge(rf, DESIRED)
    assert rf.patches[0][1] == {"Attributes": {"TER012": "VT-UTF8", "SECB001": "Enabled"}}
    assert result["pending"] == {"TER012": "VT-UTF8", "SECB001": "Enabled"}


def test_nothing_to_change_sends_nothing():
    rf = FakeRedfish(current=dict(CURRENT, **DESIRED))
    result = converge(rf, DESIRED, "LastState")
    assert rf.patches == []
    assert not result["changed"] and not result["reboot_required"] and result["pending"] == {}
    assert result["power_restore_policy"] == {"before": "LastState", "after": "LastState"}


def test_check_mode_reports_the_diff_and_sends_nothing():
    rf = FakeRedfish()
    result = converge(rf, DESIRED, "AlwaysOff", check_mode=True)
    assert rf.patches == []
    assert result["changed"] and result["pending"] == DESIRED
    assert result["diff"]["after"] == dict(DESIRED, PowerRestorePolicy="AlwaysOff")


def test_sd_without_attributes_sends_again_and_says_changed():
    """The MC13 SD body has no Attributes: a rerun before the reboot repeats the PATCH."""
    rf = FakeRedfish(sd={"@odata.id": SD}, sd_etag='W/"sd"')
    assert converge(rf, DESIRED)["changed"]
    assert len(rf.patches) == 1


@pytest.mark.parametrize("attributes, fragment", [
    ({"NOPE01": True}, "NOPE01 is not in the BIOS attribute registry"),
    ({"TER012": "VT220"}, "is not one of"),
    ({"RO001": "R23"}, "read-only"),
    ({"TER001": "true"}, "is Boolean"),
    ({"TER001": 1}, "is Boolean"),
    ({"TIM001": "10"}, "is Integer"),
    ({"TIM001": True}, "is Integer"),
    ({"TIM001": 70000}, "outside"),
])
def test_the_registry_rejects_before_anything_is_sent(attributes, fragment):
    rf = FakeRedfish()
    with pytest.raises(BiosError, match=fragment):
        converge(rf, attributes, "AlwaysOff")
    assert rf.patches == []


def test_an_integer_inside_its_bounds_is_sent():
    rf = FakeRedfish()
    converge(rf, {"TIM001": 10})
    assert rf.patches[0][1] == {"Attributes": {"TIM001": 10}}


def test_a_differing_power_restore_policy_is_patched_with_the_system_etag():
    rf = FakeRedfish()
    result = converge(rf, {}, "AlwaysOff")
    assert rf.patches == [(SYSTEM, {"PowerRestorePolicy": "AlwaysOff"}, 'W/"sys-fresh"', None)]
    assert result["changed"] and not result["reboot_required"]
    assert result["power_restore_policy"] == {"before": "LastState", "after": "AlwaysOff"}


def test_an_equal_or_unset_power_restore_policy_is_left_alone():
    for wanted in ("LastState", None, ""):
        rf = FakeRedfish()
        assert not converge(rf, {}, wanted)["changed"]
        assert rf.patches == []


def test_a_fresh_board_gets_the_bios_password_with_an_empty_old_one():
    rf = FakeRedfish()
    result = converge(rf, {}, admin_password=SECRET)
    assert rf.posts == [{"PasswordName": "SETUP001", "OldPassword": "", "NewPassword": SECRET}]
    assert result["admin_password"] == "set" and result["changed"]
    assert rf.bios_password == SECRET


def test_a_set_bios_password_is_confirmed_without_a_change():
    rf = FakeRedfish(bios_password=SECRET)
    result = converge(rf, {}, admin_password=SECRET)
    assert [p["OldPassword"] for p in rf.posts] == ["", SECRET]
    assert result["admin_password"] == "already set" and not result["changed"]


def test_another_bios_password_fails():
    rf = FakeRedfish(bios_password="someone-else")
    with pytest.raises(BiosError, match="another password is set"):
        converge(rf, {}, admin_password=SECRET)


def test_check_mode_cannot_verify_the_bios_password_and_posts_nothing():
    rf = FakeRedfish()
    result = converge(rf, {}, admin_password=SECRET, check_mode=True)
    assert rf.posts == [] and result["admin_password"] == "cannot verify, would attempt"
    assert not result["changed"]


def test_an_unknown_password_name_fails_and_lists_what_the_bmc_offers():
    rf = FakeRedfish(password_names=("Supervisor",))
    with pytest.raises(BiosError, match="Supervisor"):
        converge(rf, {}, admin_password=SECRET)
    assert rf.posts == []


def test_a_bmc_rejecting_the_password_name_on_post_fails_after_one_post():
    rf = FakeRedfish(unknown_name=True)
    with pytest.raises(BiosError, match="PasswordName SETUP001"):
        converge(rf, {}, admin_password=SECRET)
    assert len(rf.posts) == 1


def test_a_bad_attribute_fails_before_the_bios_password_is_touched():
    rf = FakeRedfish()
    with pytest.raises(BiosError):
        converge(rf, {"NOPE01": True}, admin_password=SECRET)
    assert rf.posts == [] and rf.patches == []


def test_password_then_attributes_in_one_run():
    rf = FakeRedfish()
    result = converge(rf, DESIRED, "AlwaysOff", admin_password=SECRET)
    assert len(rf.posts) == 1
    assert [p[0] for p in rf.patches] == [SD, SYSTEM]
    assert result["changed"] and result["reboot_required"]


def test_the_power_restore_patch_carries_the_etag_read_right_before_it():
    """system() answered W/"sys"; the PATCH carries the ETag re-read after the password and SD writes."""
    rf = FakeRedfish()
    converge(rf, DESIRED, "AlwaysOff", admin_password=SECRET)
    assert rf.patches[-1] == (SYSTEM, {"PowerRestorePolicy": "AlwaysOff"}, 'W/"sys-fresh"', None)
    assert rf.system_reads == 1
