"""The store binding in site.yml and the model's site view for the secret store."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, load_site_info
from fundament_secrets import load_view
from fundament_secrets.routes import Route, StoreConfig


def test_a_site_without_a_store(site):
    assert site.info.secrets is None


def test_the_binding_with_routes(copy):
    copy.append("site.yml", "secrets: {type: git-crypt, routes: {site/licences: keychain}}\n")
    assert copy.load().info.secrets == StoreConfig("git-crypt",
                                                   (Route("site/licences", "keychain"),))


@pytest.mark.parametrize("text, problem", [
    ("secrets: git-crypt\n", "secrets is a mapping {type, routes?}"),
    ("secrets: {type: Git}\n", "secrets.type 'Git' is not a provider type name"),
    ("secrets: {type: git-crypt, routes: {hostz: keychain}}\n", "namespace 'hostz'"),
    ("secrets: {type: git-crypt, vault: x}\n", "secrets: unknown key(s) vault"),
])
def test_bad_bindings_are_model_problems(copy, text, problem):
    copy.append("site.yml", text)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_registered_site_view(copy):
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    assert view.name == "example" and view.site_dir == copy.root
    assert view.config == StoreConfig("git-crypt")
    assert view.slots == () and view.shared == {}
    assert set(view.entities) == {"host", "service", "account", "person"}
    assert all(names is None for names in view.entities.values())


def test_the_view_refuses_a_bad_site_yml(copy):
    copy.append("site.yml", "secrets: {type: Git}\n")
    with pytest.raises(ModelError):
        load_view(copy.root)


def test_site_info_alone(copy):
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    assert load_site_info(copy.root).secrets == StoreConfig("git-crypt")
    copy.append("site.yml", "colour: red\n")
    with pytest.raises(ModelError, match="unknown key"):
        load_site_info(copy.root)
