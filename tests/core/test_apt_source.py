"""fix-11: one apt repository, one file. `apt_sources` plan and claim against every other file
that carries the repository: a legacy .list goes with its keyring, a mixed file keeps its other
entries, an entry that cannot go alone with another Signed-By is refused naming both files."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "collections/ansible_collections/fundament/linux/plugins/modules/apt_sources.py"


class _SourceEntry:
    """python3-apt's SourceEntry as far as the module reads it (python3-apt is not on PyPI):
    a commented line is disabled, an option block is skipped."""

    def __init__(self, line: str) -> None:
        text = line.strip()
        self.disabled = text.startswith("#")
        words = text.lstrip("#").split("#")[0].split()
        if len(words) > 1 and words[1].startswith("["):
            end = next(i for i, w in enumerate(words) if w.endswith("]"))
            words = words[:1] + words[end + 1:]
        self.invalid = len(words) < 3
        words += ["", "", ""]
        self.type, self.uri, self.dist, self.comps = words[0], words[1], words[2], [
            w for w in words[3:] if w]


@pytest.fixture(scope="module")
def apt():
    fake = types.ModuleType("aptsources.sourceslist")
    fake.SourceEntry = _SourceEntry
    sys.modules.setdefault("aptsources", types.ModuleType("aptsources"))
    sys.modules["aptsources.sourceslist"] = fake
    spec = importlib.util.spec_from_file_location("apt_sources_under_test", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    del sys.modules["aptsources.sourceslist"]


URI = "https://pkgs.example.org/debian"
OURS = "/etc/apt/keyrings/vendor.asc"


def _host(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    directory = tmp_path / "sources.list.d"
    directory.mkdir()
    main = tmp_path / "sources.list"
    main.write_text("deb http://deb.example.org/debian stable main\n")
    for name, text in files.items():
        (directory / name).write_text(text)
    return directory, main


def _plan(apt, directory, main, owned=lambda p: False):
    return apt.plan([URI], ["stable"], OURS, str(directory / "vendor.sources"),
                    str(directory), str(main), owned)


def test_a_legacy_list_of_the_repository_goes_with_the_keyring_only_it_named(apt, tmp_path):
    keyring = tmp_path / "vendor-archive-keyring.gpg"
    keyring.write_bytes(b"key")
    directory, main = _host(tmp_path, {
        "installer.list": (f"# added by the installer\n"
                           f"deb [signed-by={keyring}] {URI}/ stable main\n"),
        "vendor.sources": f"Types: deb\nURIs: {URI}\nSuites: stable\nSigned-By: {OURS}\n"})
    found = _plan(apt, directory, main)
    assert found["removed"] == [str(directory / "installer.list")]
    assert found["disabled"] == {} and found["kept"] == []
    assert found["keyrings"] == [str(keyring)]
    assert _plan(apt, directory, main, owned=lambda p: True)["keyrings"] == []


def test_a_mixed_file_keeps_its_other_entries(apt, tmp_path):
    directory, main = _host(tmp_path, {
        "mixed.sources": (f"Types: deb\nURIs: {URI}\nSuites: stable\nComponents: main\n\n"
                          "Types: deb\nURIs: https://other.example.org/apt\nSuites: stable\n")})
    main.write_text(main.read_text() + f"deb {URI} stable main\n")
    found = _plan(apt, directory, main)
    assert found["removed"] == []
    mixed = found["disabled"][str(directory / "mixed.sources")]
    first, second = mixed.split("\n\n")
    assert "Enabled: no" in first and "Enabled" not in second
    lines = found["disabled"][str(main)].splitlines()
    assert lines[0] == "deb http://deb.example.org/debian stable main"
    assert lines[1].startswith("# fundament: replaced by ")
    assert lines[1].endswith(URI + " stable main")


def test_another_suite_of_the_same_uri_stays(apt, tmp_path):
    directory, main = _host(tmp_path, {"beta.list": f"deb {URI} beta main\n"})
    assert _plan(apt, directory, main)["removed"] == []


def test_an_entry_that_cannot_go_alone_with_another_key_is_refused(apt, tmp_path):
    directory, main = _host(tmp_path, {
        "both.sources": (f"Types: deb\nURIs: {URI}\nSuites: stable beta\n"
                         "Signed-By: /usr/share/keyrings/other.gpg\n")})
    with pytest.raises(ValueError, match=r"both\.sources names .*/vendor\.sources signs it"):
        _plan(apt, directory, main)


def test_the_same_key_in_such_an_entry_is_kept_and_reported(apt, tmp_path):
    directory, main = _host(tmp_path, {
        "both.sources": f"Types: deb\nURIs: {URI}\nSuites: stable beta\nSigned-By: {OURS}\n"})
    found = _plan(apt, directory, main)
    assert found["kept"] == [{"file": str(directory / "both.sources"), "uri": URI,
                              "suite": "stable"}]
    assert found["removed"] == [] and found["disabled"] == {}


def test_a_second_plan_after_the_claim_finds_nothing(apt, tmp_path):
    directory, main = _host(tmp_path, {
        "mixed.sources": (f"Types: deb\nURIs: {URI}\nSuites: stable\n\n"
                          "Types: deb\nURIs: https://other.example.org/apt\nSuites: stable\n")})
    main.write_text(main.read_text() + f"deb {URI} stable main\n")
    for path, text in _plan(apt, directory, main)["disabled"].items():
        Path(path).write_text(text)
    again = _plan(apt, directory, main)
    assert again["removed"] == [] and again["disabled"] == {} and again["keyrings"] == []


# fix-12: python3-apt on a live node flagged the vendor's one-line list `invalid` while it
# read every field; the claim skipped the file and left the repository configured twice.
class _FlaggedSourceEntry(_SourceEntry):
    def __init__(self, line: str) -> None:
        super().__init__(line)
        if "[" in line and self.uri and self.dist:
            self.invalid = True


def test_a_list_python_apt_flags_invalid_but_reads_is_still_claimed(apt, tmp_path, monkeypatch):
    monkeypatch.setattr(apt, "SourceEntry", _FlaggedSourceEntry)
    old = tmp_path / "vendor-archive-keyring.asc"
    old.write_text("key")
    directory, main = _host(tmp_path, {
        "vendor.list": f"deb [signed-by={old}] {URI} stable main\n"})
    found = apt.plan([URI], ["stable"], OURS, str(directory / "vendor.sources"),
                     str(directory), str(main))
    assert found["removed"] == [str(directory / "vendor.list")]
    assert found["keyrings"] == [str(old)]
