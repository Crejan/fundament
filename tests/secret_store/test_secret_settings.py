"""Controller settings, the environment override, provider schemas, routes and the site loader."""

import pytest
from secret_fakes import MemoryProvider

from fundament_secrets import SettingsError, load_settings, load_view, parse_config
from fundament_secrets.routes import Route, StoreConfig

TYPES = ["git-crypt", "keychain", "git"]


def test_no_file_is_no_settings(tmp_path):
    assert load_settings("example", path=tmp_path / "none.toml", env={}, types=TYPES) == {}


def settings_file(tmp_path, monkeypatch, text: str):
    """The site's settings file at its default place, home being the temp directory."""
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".config" / "fundament" / "secrets" / "example.toml"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    return path


def test_tables_and_env_override(tmp_path, monkeypatch):
    path = settings_file(tmp_path, monkeypatch,
                         '[git-crypt]\ncheckout = "/srv/store"\nlock_wait_sec = 5\n')
    env = {"FUNDAMENT_SECRETS_GIT_CRYPT_LOCK_WAIT_SEC": "9", "FUNDAMENT_SECRETS_GIT_REMOTE": "up",
           "OTHER": "x"}
    out = load_settings("example", path=path, env=env, types=TYPES)
    assert out == {"git-crypt": {"checkout": "/srv/store", "lock_wait_sec": "9"},
                   "git": {"remote": "up"}}


@pytest.mark.parametrize("text, match", [
    ("[vault]\nx = 1\n", "not a provider type"),
    ("git-crypt = 1\n", "table"),
    ("[git-crypt\n", "not TOML"),
])
def test_bad_files(tmp_path, monkeypatch, text, match):
    path = settings_file(tmp_path, monkeypatch, text)
    with pytest.raises(SettingsError, match=match):
        load_settings("example", path=path, env={}, types=TYPES)


def test_env_naming_no_type_is_refused(tmp_path):
    with pytest.raises(SettingsError, match="names no provider type"):
        load_settings("example", path=tmp_path / "x", env={"FUNDAMENT_SECRETS_VAULT_URL": "x"},
                      types=TYPES)


def test_default_path_is_per_site(tmp_path, monkeypatch):
    settings_file(tmp_path, monkeypatch, '[keychain]\naccess_group = "T.g"\n')
    assert load_settings("example", env={}, types=TYPES) == {"keychain": {"access_group": "T.g"}}


def test_a_settings_file_outside_the_rule_is_refused(tmp_path, monkeypatch):
    """Review 2 finding 3c: the file says where the store is; an agent that could rewrite
    it points the operator's next write at a store the agent reads."""
    path = settings_file(tmp_path, monkeypatch, '[git-crypt]\ncheckout = "/x"\n')
    outside = tmp_path / ".config" / "fundament" / "example.toml"
    outside.write_text(path.read_text())
    with pytest.raises(SettingsError, match="no 'secrets' path segment"):
        load_settings("example", path=outside, env={}, types=TYPES)
    link = tmp_path / "linked.toml"
    link.symlink_to(path)
    with pytest.raises(SettingsError, match="not its real path"):
        load_settings("example", path=link, env={}, types=TYPES)
    path.chmod(0o620)
    with pytest.raises(SettingsError, match="not group or other writable"):
        load_settings("example", env={}, types=TYPES)


def test_provider_schema_coerces_refuses_and_reports_unconfigured():
    p = MemoryProvider(settings={"max_bytes": "64"})
    assert p.settings["max_bytes"] == 64
    with pytest.raises(SettingsError, match="unknown setting"):
        MemoryProvider(settings={"colour": "red"})
    with pytest.raises(SettingsError, match="expected int"):
        MemoryProvider(settings={"max_bytes": "lots"})


def test_routes_longest_prefix_on_whole_segments():
    config = StoreConfig("git-crypt", (Route("host", "keychain"), Route("host/h1/big", "files")))
    assert config.provider_for("host/h1/key") == "keychain"
    assert config.provider_for("host/h1/big/blob") == "files"
    assert config.provider_for("host/h1/bigger") == "keychain"
    assert config.provider_for("site/x") == "git-crypt"
    assert config.types == ["git-crypt", "keychain", "files"]


def test_parse_config_collects_problems():
    problems: list[str] = []
    assert parse_config({"type": "git-crypt", "routes": {"host": "keychain"}}, "w",
                        problems) == StoreConfig("git-crypt", (Route("host", "keychain"),))
    assert problems == []
    assert parse_config({"type": "Bad", "routes": {"hostz": "x", "site": "Bad"}, "x": 1},
                        "w", problems) is None
    assert len(problems) == 4
    problems = []
    parse_config({"type": "a", "routes": {"site": "a"}}, "w", problems)
    assert "routes to the primary" in problems[0]


def test_load_view_without_a_loader_names_the_model(monkeypatch):
    import fundament_secrets.site as site

    monkeypatch.setattr(site, "entry_points", lambda group: [])
    with pytest.raises(SettingsError, match="fundament-model"):
        load_view("/nowhere")


def test_open_store_binds_view_settings_and_providers(monkeypatch, tmp_path):
    import fundament_secrets.store as store_mod
    from fundament_secrets import SiteView

    view = SiteView("example", tmp_path, StoreConfig("memory", (Route("host", "files"),)))
    monkeypatch.setattr(store_mod, "load_view", lambda site_dir: view)
    monkeypatch.setattr(store_mod, "provider_class", lambda t: MemoryProvider)
    monkeypatch.setattr("fundament_secrets.provider.provider_types", lambda: ["memory", "files"])
    path = settings_file(tmp_path, monkeypatch, "[memory]\nmax_bytes = 10\n")
    store = store_mod.open_store(tmp_path, settings_path=path,
                                 env={"FUNDAMENT_SECRETS_FILES_MAX_BYTES": "3"})
    assert set(store.providers) == {"memory", "files"}
    assert store.providers["memory"].limits.max_bytes == 10
    assert store.providers["files"].limits.max_bytes == 3


def test_open_store_without_a_binding(monkeypatch, tmp_path):
    import fundament_secrets.store as store_mod
    from fundament_secrets import SiteView

    monkeypatch.setattr(store_mod, "load_view", lambda d: SiteView("example", tmp_path, None))
    with pytest.raises(SettingsError, match="no secrets"):
        store_mod.open_store(tmp_path)


def test_a_symlinked_home_finds_its_default_settings(tmp_path, monkeypatch):
    """Review round 1 finding 1: the default path was built from the unresolved home, which
    the path rule refuses, and the CLI and the plugins pass no other path."""
    real = tmp_path / "real-home"
    real.mkdir()
    link = tmp_path / "home-link"
    link.symlink_to(real)
    settings_file(real, monkeypatch, '[keychain]\naccess_group = "T.g"\n')
    monkeypatch.setenv("HOME", str(link))
    assert load_settings("example", env={}, types=TYPES) == {"keychain": {"access_group": "T.g"}}


def test_the_020_settings_place_is_named_not_read(tmp_path, monkeypatch):
    """Review round 1 finding 5: the old file was ignored silently."""
    import fundament_secrets.store as store_mod
    from fundament_secrets import SiteView

    monkeypatch.setenv("HOME", str(tmp_path))
    old = tmp_path / ".config" / "fundament" / "example.toml"
    old.parent.mkdir(parents=True)
    old.write_text('[memory]\nmax_bytes = 10\n')
    view = SiteView("example", tmp_path, StoreConfig("memory"))
    monkeypatch.setattr(store_mod, "load_view", lambda site_dir: view)
    monkeypatch.setattr(store_mod, "provider_class", lambda t: RequiredProvider)
    monkeypatch.setattr("fundament_secrets.provider.provider_types", lambda: ["memory"])
    status = store_mod.open_store(tmp_path, env={}).status()["memory"]
    new = tmp_path / ".config" / "fundament" / "secrets" / "example.toml"
    assert status.state == "unconfigured"
    assert f"{old} is the settings file's place before" in status.detail
    assert f"move it to {new}" in status.detail


class RequiredProvider(MemoryProvider):
    from fundament_secrets.provider import REQUIRED

    settings_schema = {"checkout": (str, REQUIRED)}

    def status(self, *, remote=False):
        return self.unconfigured() or super().status(remote=remote)
