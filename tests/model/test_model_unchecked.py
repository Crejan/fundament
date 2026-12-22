"""A missing checksum of a fetched artifact loads and is a finding that names the artifact; a
checksum the product pins is none."""

from __future__ import annotations

from fundament_model.unchecked import unchecked_fetches


def test_a_missing_checksum_loads_and_is_a_finding_with_the_artifacts_name(copy, copy_hosted):
    assert unchecked_fetches(copy.load()) == []
    digest = "7342cb83db5fcef5701864a7f4e8df1a3c3071fce684c6361c82288a16995f62"
    copy.replace("virt.yml", f'    sha256: "{digest}"\n', "")
    found = unchecked_fetches(copy.load())
    assert len(found) == 1 and found[0].startswith("image rocky-ct (virt.yml): fetched from ")

    # The chat server's installer: its default version is the role's pin, another one is not.
    assert unchecked_fetches(copy_hosted.load()) == []
    copy_hosted.append("hosts/docs.yml", "  fundament.edge.zulip.zulip_version: '0.1'\n")
    assert [line.split(":")[0] for line in unchecked_fetches(copy_hosted.load())] == ["host docs"]
    copy_hosted.append("hosts/docs.yml",
                       f"  fundament.edge.zulip.zulip_installer_sha256: {'a' * 64}\n")
    assert unchecked_fetches(copy_hosted.load()) == []
