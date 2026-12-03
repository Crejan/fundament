"""Adding a kernel parameter without losing the boot: every case is a line a real host could be
carrying, and the editor is the part that has to be right before anything reboots."""

import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEMPLATE = (ROOT / "collections/ansible_collections/fundament/virt/roles/proxmox/templates"
            / "fundament-kernel-cmdline.j2")
SCRATCH = tempfile.TemporaryDirectory()  # removed when the interpreter exits
# The role renders the kit's interpreter into the first line; nothing else is templated.
SCRIPT = pathlib.Path(SCRATCH.name) / "kernel_cmdline.py"
SCRIPT.write_text(TEMPLATE.read_text().split("\n", 1)[1])

_spec = importlib.util.spec_from_file_location("kernel_cmdline", SCRIPT)
KC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(KC)

INTEL = ["intel_iommu=on", "iommu=pt"]


def run(path, fmt, *ensure, check=False):
    """The program as the play starts it: the format, the file and the
    parameters as arguments, the dry run in the environment."""
    env = dict(os.environ,
               KERNEL_CMDLINE_CHECK="True" if check else "False")
    p = subprocess.run([sys.executable, str(SCRIPT), fmt, str(path), *ensure],
                       capture_output=True, text=True, env=env)
    return p.returncode, json.loads(p.stdout or "{}")


# --- the merge itself -------------------------------------------------------


def test_everything_already_on_the_line_survives():
    """The defect that bites even on a host the old literal was correct for."""
    before = "root=ZFS=rpool/ROOT/pve-1 boot=zfs quiet"
    after = KC.merge(before, INTEL)
    for token in before.split():
        assert token in after.split(), token
    assert after == before + " intel_iommu=on iommu=pt"


def test_a_parameter_is_not_added_twice():
    once = KC.merge("root=ZFS=rpool/ROOT/pve-1", INTEL)
    assert KC.merge(once, INTEL) == once


def test_the_same_parameter_with_another_value_is_replaced_in_place():
    """`intel_iommu=off` set by hand must become `on`, and stay where it was,
    so reading the line still shows the order the operator wrote."""
    after = KC.merge("quiet intel_iommu=off splash", INTEL)
    assert after == "quiet intel_iommu=on splash iommu=pt"


def test_a_bare_parameter_is_its_own_name():
    """`quiet` has no `=`; matching on the whole token would make every bare
    parameter collide with every other."""
    assert KC.merge("quiet splash", ["nomodeset"]) == "quiet splash nomodeset"
    assert KC.merge("quiet", ["quiet"]) == "quiet"


def test_an_empty_line_is_not_a_reason_to_refuse():
    assert KC.merge("", INTEL) == "intel_iommu=on iommu=pt"


def test_a_value_containing_an_equals_sign_is_left_whole():
    before = "root=ZFS=rpool/ROOT/pve-1"
    assert KC.merge(before, INTEL).startswith(before)


# --- the two files ----------------------------------------------------------


def test_the_proxmox_boot_tool_file_is_one_bare_line(tmp_path):
    """the node's file. No quoting, no key, and `proxmox-boot-tool refresh`
    reads it as-is."""
    path = tmp_path / "cmdline"
    path.write_text("root=ZFS=rpool/ROOT/pve-1 boot=zfs\n")
    rc, out = run(path, "cmdline", *INTEL)
    assert rc == 0 and out["changed"]
    assert path.read_text() == \
        "root=ZFS=rpool/ROOT/pve-1 boot=zfs intel_iommu=on iommu=pt\n"


def test_the_grub_file_keeps_every_other_line(tmp_path):
    """a node's shape, were it ever to set the variable: only the one line may
    move, and the quoting has to come back."""
    path = tmp_path / "grub"
    path.write_text('GRUB_DEFAULT=0\n'
                    'GRUB_CMDLINE_LINUX="quiet"\n'
                    'GRUB_CMDLINE_LINUX_DEFAULT=""\n')
    rc, out = run(path, "grub", "amd_iommu=on", "iommu=pt")
    assert rc == 0 and out["changed"]
    assert path.read_text() == (
        'GRUB_DEFAULT=0\n'
        'GRUB_CMDLINE_LINUX="quiet amd_iommu=on iommu=pt"\n'
        'GRUB_CMDLINE_LINUX_DEFAULT=""\n')


def test_the_other_grub_cmdline_variable_is_not_touched(tmp_path):
    """GRUB_CMDLINE_LINUX_DEFAULT and GRUB_CMDLINE_LINUX differ by a suffix; a
    loose regexp would edit whichever came first."""
    path = tmp_path / "grub"
    path.write_text('GRUB_CMDLINE_LINUX_DEFAULT="audit=1"\n'
                    'GRUB_CMDLINE_LINUX="quiet"\n')
    run(path, "grub", *INTEL)
    assert 'GRUB_CMDLINE_LINUX_DEFAULT="audit=1"' in path.read_text()


def test_a_second_run_changes_nothing(tmp_path):
    path = tmp_path / "cmdline"
    path.write_text("root=ZFS=rpool/ROOT/pve-1\n")
    assert run(path, "cmdline", *INTEL)[1]["changed"]
    rc, out = run(path, "cmdline", *INTEL)
    assert rc == 0 and out["changed"] is False
    assert out["added"] == []


def test_check_mode_reports_and_writes_nothing(tmp_path):
    path = tmp_path / "cmdline"
    path.write_text("root=ZFS=rpool/ROOT/pve-1\n")
    rc, out = run(path, "cmdline", *INTEL, check=True)
    assert rc == 0 and out["changed"]
    assert out["added"] == INTEL
    assert path.read_text() == "root=ZFS=rpool/ROOT/pve-1\n"


# --- refusing rather than guessing ------------------------------------------


def test_a_grub_file_without_the_line_is_an_error_not_an_append(tmp_path):
    """Appending a line GRUB never had would arm a command line nobody meant."""
    path = tmp_path / "grub"
    path.write_text("GRUB_DEFAULT=0\n")
    rc, out = run(path, "grub", *INTEL)
    assert rc == 1 and out["failed"]


def test_a_cmdline_file_with_two_lines_is_an_error(tmp_path):
    """proxmox-boot-tool reads the first line only, so a second one is a state
    somebody has to look at, not one to silently pick from."""
    path = tmp_path / "cmdline"
    path.write_text("root=ZFS=rpool/ROOT/pve-1\nboot=zfs\n")
    rc, out = run(path, "cmdline", *INTEL)
    assert rc == 1 and out["failed"]


def test_a_missing_file_is_an_error(tmp_path):
    rc, out = run(tmp_path / "absent", "cmdline", *INTEL)
    assert rc == 1 and out["failed"]


def test_comments_in_the_cmdline_file_are_ignored(tmp_path):
    path = tmp_path / "cmdline"
    path.write_text("# set by hand\nroot=ZFS=rpool/ROOT/pve-1\n")
    rc, out = run(path, "cmdline", *INTEL)
    assert rc == 0
    assert out["after"] == "root=ZFS=rpool/ROOT/pve-1 intel_iommu=on iommu=pt"


def test_the_file_is_replaced_atomically(tmp_path):
    """A boot file half-written by an interrupted run is an unbootable host.
    The library's writer is the one that also syncs the file before the
    rename; the copy this program carried did not."""
    assert "atomic_write" in SCRIPT.read_text()
    assert "tempfile" not in SCRIPT.read_text()
    path = tmp_path / "cmdline"
    path.write_text("quiet\n")
    run(path, "cmdline", *INTEL)
    assert [p.name for p in tmp_path.iterdir()] == ["cmdline"]
    assert oct(path.stat().st_mode & 0o777) == "0o644"


# --- what the first reading with the library in mind found ------------------


def test_a_later_duplicate_cannot_win_over_the_value_set_here():
    """The kernel takes the LAST occurrence of a parameter. The merge replaced
    the first `iommu=` it met and left a later `iommu=off` standing, so the
    line read as converged and the host booted without what was asked for."""
    after = KC.merge("quiet intel_iommu=on iommu=pt splash intel_iommu=off", INTEL)
    assert after == "quiet intel_iommu=on iommu=pt splash"


def test_a_grub_file_that_assigns_the_line_twice_is_an_error(tmp_path):
    """/etc/default/grub is sourced, so the last assignment is the one in
    force. The reader took the FIRST: with the parameters on the first line
    and not on the second it reported `changed: false`, wrote nothing, and
    the host kept booting without an IOMMU - the silent failure the role's
    own comment warns about."""
    path = tmp_path / "grub"
    text = ('GRUB_CMDLINE_LINUX="quiet intel_iommu=on iommu=pt"\n'
            'GRUB_CMDLINE_LINUX="quiet"\n')
    path.write_text(text)
    rc, out = run(path, "grub", *INTEL)
    assert rc == 1 and out["failed"] and "2 times" in out["msg"]
    assert path.read_text() == text


@pytest.mark.parametrize("parameter", [
    'foo="a b"',          # ends the quoted grub value early
    "foo=$(reboot)",      # the grub file is sourced by a shell
    "foo=`id`",
    "isolcpus=2 3",       # two parameters to the next reader, never converged
    "",
])
def test_a_parameter_that_would_be_code_or_two_parameters_is_refused(tmp_path, parameter):
    path = tmp_path / "grub"
    text = 'GRUB_CMDLINE_LINUX="quiet"\n'
    path.write_text(text)
    rc, out = run(path, "grub", parameter)
    assert rc == 1 and out["failed"]
    assert path.read_text() == text


def test_a_parameter_with_commas_arrives_whole(tmp_path):
    """Why the parameters are arguments and not a comma-separated variable."""
    path = tmp_path / "cmdline"
    path.write_text("quiet\n")
    rc, out = run(path, "cmdline", "isolcpus=domain,managed_irq,2-7")
    assert rc == 0 and out["after"] == "quiet isolcpus=domain,managed_irq,2-7"


def test_an_indented_comment_is_a_comment(tmp_path):
    """The reader tested the unstripped line, so an indented `#` line counted
    as a second command line and the run refused the file."""
    path = tmp_path / "cmdline"
    path.write_text("  # set by hand\nquiet\n")
    rc, out = run(path, "cmdline", *INTEL)
    assert rc == 0 and out["after"] == "quiet intel_iommu=on iommu=pt"


def test_a_failure_says_why_on_stderr_for_the_play_to_show(tmp_path):
    """Plain, with no priority marker: the only reader is a play's output."""
    env = dict(os.environ, PYTHONPATH=str(ROOT / "host"))
    p = subprocess.run([sys.executable, str(SCRIPT), "cmdline", str(tmp_path / "absent")],
                       capture_output=True, text=True, env=env)
    assert p.returncode == 1 and p.stderr.startswith("kernel-cmdline: ")
    assert json.loads(p.stdout)["failed"]


def test_an_unknown_format_is_refused_before_any_file_is_read(tmp_path):
    rc, out = run(tmp_path / "cmdline", "systemd-boot", *INTEL)
    assert rc == 1 and "usage" in out["msg"]


@pytest.mark.parametrize("mode", ["cmdline", "grub"])
def test_the_result_is_readable_again(tmp_path, mode):
    """Round trip: what the writer emits is what the reader takes back, or the
    second converge reports a change forever."""
    path = tmp_path / "f"
    path.write_text("quiet\n" if mode == "cmdline"
                    else 'GRUB_CMDLINE_LINUX="quiet"\n')
    run(path, mode, *INTEL)
    reader = KC.FORMATS[mode][0]
    assert reader(str(path)) == "quiet intel_iommu=on iommu=pt"
