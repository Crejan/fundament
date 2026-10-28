"""Tags are names and role names are collection role names, checked at load (converge
runner fixes, rulings 1 and 2): no site row reaches the run as a template or a path."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fundament_model import ModelError
from fundament_model._check import ANSIBLE_TAGS, ROLE
from fundament_model.rolespecs import collect

KIOSK = "{role: example.site.kiosk, phase: service}"


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_template_tag_is_refused(copy):
    copy.replace("catalogue/profiles.yml", KIOSK,
                 "{role: example.site.kiosk, phase: service, "
                 "tags: [\"{{ lookup('pipe', 'id -un') }}\"]}")
    fails(copy, "profile kiosk row 0: tags: {{ lookup('pipe', 'id -un') }} not valid name(s)")


@pytest.mark.parametrize("tag", ANSIBLE_TAGS)
def test_each_special_tag_is_refused_by_name(copy, tag):
    copy.replace("catalogue/profiles.yml", KIOSK,
                 f"{{role: example.site.kiosk, phase: service, tags: [{tag}]}}")
    fails(copy, f"profile kiosk row 0: tag {tag} is one of Ansible's special tags")


def test_a_tag_with_a_trailing_newline_is_refused(copy):
    copy.replace("catalogue/profiles.yml", KIOSK,
                 '{role: example.site.kiosk, phase: service, tags: ["drivers\\n"]}')
    fails(copy, "profile kiosk row 0: tags: drivers\n not valid name(s)")


@pytest.mark.parametrize("name", [
    "/tmp/evilrole", "../evilrole", "evilrole", "example.evilrole", "example.site.evil-role",
    "example.site.kiosk.extra", "Example.site.kiosk", "example.site.kiosk\n", "1x.site.kiosk",
])
def test_the_role_shape(name):
    assert not ROLE.fullmatch(name)


def test_the_fixture_and_product_roles_have_the_shape(site):
    assert all(ROLE.fullmatch(r) for r in site.catalogue.roles)


@pytest.mark.parametrize("role", ["/tmp/evilrole", "evilrole", "example.site"])
def test_a_row_role_that_is_no_role_name_is_refused(copy, role):
    copy.replace("catalogue/profiles.yml", KIOSK, f"{{role: '{role}', phase: service}}")
    fails(copy, f"profile kiosk row 0: role {role!r} is not a valid name")


def test_an_after_entry_that_is_no_role_name_is_refused(copy):
    copy.replace("catalogue/profiles.yml", KIOSK,
                 "{role: example.site.kiosk, phase: service, after: [/x/journal], why: x}")
    fails(copy, "profile kiosk row 0: after: /x/journal not valid name(s)")


@pytest.mark.parametrize("key", ["/tmp/evilrole", "evilrole", "example.site.evil-role"])
def test_a_roles_yml_key_that_is_no_role_name_is_refused(copy, key):
    roles = copy.data("catalogue/roles.yml")
    roles[key] = {"params": {}}
    copy.write("catalogue/roles.yml", roles)
    fails(copy, f"roles.yml role {key}: not a collection role name")


def test_a_site_role_in_the_product_namespace_is_refused(copy):
    roles = copy.data("catalogue/roles.yml")
    roles["fundament.core.lectern"] = {"params": {}}
    copy.write("catalogue/roles.yml", roles)
    fails(copy, "role fundament.core.lectern lies in the product's namespace fundament; a "
                "site role takes the site's own namespace")


def test_a_role_directory_that_is_no_role_name_is_a_problem(tmp_path: Path):
    meta = tmp_path / "ansible_collections" / "example" / "site" / "roles" / "evil-role" / "meta"
    meta.mkdir(parents=True)
    (meta / "argument_specs.yml").write_text("argument_specs: {main: {options: {}}}\n")
    with pytest.raises(ModelError, match="example.site.evil-role is not a collection role name"):
        collect(tmp_path)


def test_the_review_path_role_fails_at_load_site(copy):
    """Decision 45 (c), the review's r1 case: a roles.yml key that is a path and the row
    naming it are load refusals naming the key, before anything reaches a runner."""
    path = "/tmp/fixture/r1/evilrole"
    roles = copy.data("catalogue/roles.yml")
    roles[path] = {"params": {}}
    copy.write("catalogue/roles.yml", roles)
    copy.replace("catalogue/profiles.yml", KIOSK, f"{{role: '{path}', phase: service}}")
    with pytest.raises(ModelError) as caught:
        copy.load()
    problems = caught.value.problems
    assert f"roles.yml role {path}: not a collection role name " \
           "<namespace>.<collection>.<role>" in problems
    assert f"profile kiosk row 0: role {path!r} is not a valid name" in problems
