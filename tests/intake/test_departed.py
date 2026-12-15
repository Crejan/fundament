"""A host that left the model: the plan names what the former model derived for other holders
and the current one does not, each with what removes it."""

import json
import subprocess

from fundament_intake.cli import names_main


def _git(site_dir, *args):
    subprocess.run(["git", "-C", str(site_dir), "-c", "user.email=test@example.org",
                    "-c", "user.name=Test", *args], check=True, capture_output=True)


def _edit(site_dir, rel, old, new):
    path = site_dir / rel
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def test_a_departed_hosts_leftovers_are_listed(site_dir, capsys):
    """desk1 is removed with what names it: its file, its attachment row, the flow to its
    interface, the pool slot and the maintenance reference. The fixture's appliance, directory
    and scan host held items for it, and the store its refs; no other item exists here."""
    _git(site_dir, "init", "-q")
    _git(site_dir, "add", "-A")
    _git(site_dir, "commit", "-q", "-m", "fixture")
    (site_dir / "hosts" / "desk1.yml").unlink()
    _edit(site_dir, "attachments/office.yml", "20: {owner: desk1}\n", "")
    _edit(site_dir, "policy.yml", "  fieldbus:\n    from: {host: hv1}\n"
          "    to: {interface: {host: desk1, name: fb0}}\n    action: allow\n"
          "    category: field\n", "")
    _edit(site_dir, "maintenance.yml", "reference_host: desk1", "reference_host: old1")
    _edit(site_dir, "names.yml", "[desk1, old1, everest]", "[old1, everest]")

    assert names_main(["--json", "departed", "desk1", "--site", str(site_dir)]) == 0
    result = json.loads(capsys.readouterr().out)["result"]

    found = {(x["item"], x["where"]) for x in result["leftovers"]}
    assert found == {(1, "fw"), (3, "dir1"), (4, "store"), (9, "store")}
    how = {x["how"] for x in result["leftovers"]}
    assert "on dir1, as the directory's admin: ipa host-del desk1.office.example.org" in how
    assert ("on store, as root: ssh-keygen -R desk1.office.example.org "
            "-f /root/.ssh/known_hosts_inventory_pull") in how
    assert any(h.startswith("fundament secret rm host/desk1/ssh-host-key") for h in how)
