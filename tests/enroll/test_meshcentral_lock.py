"""The lock the remote console's role installs (meshcentral's files/)."""
import json
import pathlib

import yaml

ROLE = (pathlib.Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/enroll/roles/meshcentral")


def test_meshcentral_lock_holds_the_default_release():
    release = yaml.safe_load((ROLE / "defaults/main.yml").read_text())["meshcentral_version"]
    wanted = json.loads((ROLE / "files/package.json").read_text())["dependencies"]
    locked = json.loads((ROLE / "files/package-lock.json").read_text())["packages"]
    assert wanted["meshcentral"] == release
    assert locked[""]["dependencies"] == wanted
    # exact: a range here would let the next lock pick another version unnoticed
    assert {name: locked[f"node_modules/{name}"]["version"] for name in wanted} == wanted
    assert all(entry["resolved"].startswith("https://registry.npmjs.org/") and entry["integrity"]
               for path, entry in locked.items() if path)
