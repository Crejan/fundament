"""A person's Mac backed up at the site's off-site provider: what the site's store holds for it
(nothing: the password is made on the Mac, the bound key by its pledge) and what the offboarding
says of a leaver's account."""

from __future__ import annotations

from fundament_model.leaver import holders
from fundament_model.secret_slots import slot_refs

HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIqI4910CfGV/VLbLTy6XXLKZwm/HZQSG/N0iAG0D29c"
BOUND = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIE5dw6ofRdfVqNUZsNMfszLjYqRtO43ol32D1uPybOU"
BLOCK = f"""    person_backups:
      account: "mac-{{login}}"
      path: restic
      quota: 200G
      host_key: "{HOST_KEY}"
      fresh_within_hours: 72
      stale_after_hours: 168
"""


def _delivering(copy, *, key: str | None = None, left: str | None = None):
    """example-two with the provider stating the block and carol's Mac backed up."""
    copy.replace("site.yml", "    snapshot_ttl: 30d\n", "    snapshot_ttl: 30d\n" + BLOCK)
    row = f"  mac_backup: {{key: \"{key}\"}}\n" if key else "  mac_backup: {}\n"
    if left:
        row += f"  enabled: false\n  left: {left}\n"
    copy.replace("persons.yml", "  login: key+password\n  root: true\n",
                 "  login: key+password\n  root: true\n" + row)


def test_a_mac_backup_derives_no_secret_in_the_sites_store(copy_two):
    before = slot_refs(copy_two.load())
    _delivering(copy_two, key=BOUND)
    site = copy_two.load()
    assert site.persons["carol"].mac_backup is not None
    assert slot_refs(site) == before


def test_a_leavers_backup_account_loses_its_key_at_the_offboarding(copy_two):
    _delivering(copy_two, key=BOUND, left="2026-11-01")
    [held] = [h for h in holders(copy_two.load(), "carol")
              if h.holder == "off-site account far-box"]
    assert "mac-carol" in held.detail and "mac-carol" in held.do
    assert "remove the bound key" in held.do and BOUND in held.do
