"""Tags are names and role names are collection role names, checked at load (converge
runner fixes, rulings 1 and 2): no site row reaches the run as a template or a path."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model._check import ROLE

KIOSK = "{role: example.site.kiosk, phase: service, bind: base}"


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


@pytest.mark.parametrize("name", [
    "/tmp/evilrole", "../evilrole", "evilrole", "example.evilrole", "example.site.evil-role",
    "example.site.kiosk.extra", "Example.site.kiosk", "example.site.kiosk\n", "1x.site.kiosk",
])
def test_the_role_shape(name):
    assert not ROLE.fullmatch(name)


@pytest.mark.parametrize("role", ["/tmp/evilrole", "evilrole", "example.site"])
def test_a_row_role_that_is_no_role_name_is_refused(copy, role):
    copy.replace("catalogue/profiles.yml", KIOSK, f"{{role: '{role}', phase: service}}")
    fails(copy, f"profile kiosk row 0: role {role!r} is not a valid name")


def test_a_site_role_in_the_product_namespace_is_refused(copy):
    copy.role("fundament.core.lectern", {})
    fails(copy, "role fundament.core.lectern lies in the product's namespace fundament; a "
                "site role takes the site's own namespace")


