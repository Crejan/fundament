"""The install of a published release (tools/probe/install_release.py), against a stand-in of the
download address: a directory served over HTTP the way a release's files are, `<source>/v<version>/
<file>`. The tool goes into a directory of the test's own (UV_TOOL_DIR, UV_TOOL_BIN_DIR), never the
account's, and the wheels are stand-ins without dependencies, so the run needs no index.

What is not modelled is GitHub: its redirect to the object store and its rate limits. The first
real download is the operator's run of the release on the Mac.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "probe" / "install_release.py"
VERSION = "0.8.0"
DISTRIBUTIONS = ("model", "secrets", "cli", "iso", "intake")


def isolated(home: Path) -> dict[str, str]:
    """The environment of an install in a HOME of the test's own, where uv's managed
    interpreters of the real home are out of sight."""
    env = {key: value for key, value in os.environ.items()
           if key not in ("CLAUDECODE", "UV_PYTHON_INSTALL_DIR", "XDG_DATA_HOME")}
    env["HOME"] = str(home)
    return env


def system_python() -> str:
    """The version of an interpreter on the PATH that uv finds in that environment."""
    with tempfile.TemporaryDirectory(prefix="home-") as home:
        for version in ("3.14", "3.13", "3.12", "3.11"):
            done = subprocess.run(["uv", "python", "find", "--system", version],
                                  capture_output=True, env=isolated(Path(home)))
            if done.returncode == 0:
                return version
    return ""


PYTHON = system_python()


def wheel(path: Path, name: str, marker: str) -> None:
    """A wheel of a package without dependencies; the cli one has the `fundament` command."""
    dist = f"fundament_{name}-{VERSION}.dist-info"
    files = {
        f"fundament_{name}/__init__.py": f"def main():\n    print({marker!r})\n",
        f"{dist}/METADATA": (f"Metadata-Version: 2.1\nName: fundament-{name}\n"
                             f"Version: {VERSION}\nProvides-Extra: docs\n"),
        f"{dist}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\n"
                         "Tag: py3-none-any\n",
    }
    if name == "cli":
        files[f"{dist}/entry_points.txt"] = (
            f"[console_scripts]\nfundament = fundament_{name}:main\n")
    record = "".join(f"{item},,\n" for item in [*files, f"{dist}/RECORD"])
    with zipfile.ZipFile(path, "w") as out:
        for item, text in files.items():
            out.writestr(item, text)
        out.writestr(f"{dist}/RECORD", record)


class Release:
    """The files of one release as the operator's build leaves them, and the checksum of the one
    SHA256SUMS the site would pin."""

    def __init__(self, root: Path, marker: str):
        self.dir = root / f"v{VERSION}"
        self.dir.mkdir(parents=True)
        for name in DISTRIBUTIONS:
            wheel(self.dir / f"fundament_{name}-{VERSION}-py3-none-any.whl", name, marker)
        (self.dir / "constraints.txt").write_text("")
        (self.dir / "python-version").write_text(PYTHON + "\n")
        self.marker = marker
        self.write_sums()

    def write_sums(self) -> None:
        lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"
                 for path in sorted(self.dir.iterdir()) if path.name != "SHA256SUMS"]
        (self.dir / "SHA256SUMS").write_text("\n".join(lines) + "\n")

    @property
    def checksum(self) -> str:
        return hashlib.sha256((self.dir / "SHA256SUMS").read_bytes()).hexdigest()


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


class Site:
    """The stand-in download address and the throwaway tool directory the installs go into."""

    def __init__(self, base: Path):
        self.base = base
        self.served = base / "served"
        self.served.mkdir()
        handler = functools.partial(Quiet, directory=str(self.served))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01},
                         daemon=True).start()
        self.source = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.env = isolated(base / "home")
        self.env.update(UV_TOOL_DIR=str(base / "tools"),
                        UV_TOOL_BIN_DIR=str(base / "bin"), UV_CACHE_DIR=str(base / "cache"),
                        UV_NO_PROGRESS="1")
        (base / "home").mkdir()

    def publish(self, marker: str) -> Release:
        shutil.rmtree(self.served / f"v{VERSION}", ignore_errors=True)
        return Release(self.served, marker)

    def install(self, checksum: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--release", VERSION, "--checksum", checksum,
             "--source", self.source, "--log-dir", str(self.base / "logs")],
            capture_output=True, text=True, env=self.env, timeout=300)

    def installed(self) -> str:
        """What the installed `fundament` says, or '' where there is none."""
        tool = self.base / "bin" / "fundament"
        if not tool.exists():
            return ""
        return subprocess.run([str(tool)], capture_output=True, text=True, env=self.env,
                              check=True).stdout.strip()

    def origin_is_recorded(self) -> bool:
        """The record names the wheel the installed package says it came from (PEP 610), which
        is what lets `fundament --version` tell this install from a later build."""
        venv = self.base / "tools" / "fundament-cli"
        (info,) = venv.glob("lib/python*/site-packages/fundament_cli-*.dist-info")
        url = json.loads((info / "direct_url.json").read_text())["url"]
        wheel = json.loads((venv / "fundament-release.json").read_text())["wheel"]
        return url == Path(wheel).as_uri()

    def record(self) -> str:
        path = self.base / "tools" / "fundament-cli" / "fundament-release.json"
        return path.read_text() if path.exists() else ""


@pytest.fixture
def site(tmp_path: Path):
    if not PYTHON:
        pytest.skip("uv finds no Python on the PATH here")
    made = Site(tmp_path)
    yield made
    made.server.shutdown()


def changed_wheel(release: Release) -> None:
    """A file that is not the one SHA256SUMS names, served under its name."""
    path = release.dir / f"fundament_cli-{VERSION}-py3-none-any.whl"
    wheel(path, "cli", "tampered")


def changed_sums(release: Release) -> None:
    """A SHA256SUMS that is not the one the site pinned."""
    path = release.dir / "SHA256SUMS"
    path.write_text(path.read_text().replace("0", "1", 1))


def extra_file(release: Release) -> None:
    """A SHA256SUMS that the pin matches, naming a file outside the release's own names."""
    (release.dir / "fundament_extra-0.8.0-py3-none-any.whl").write_bytes(b"x")
    release.write_sums()


def missing_file(release: Release) -> None:
    """A release whose SHA256SUMS names a file the server does not have."""
    (release.dir / "constraints.txt").unlink()


@pytest.mark.parametrize("tamper", [changed_wheel, changed_sums, extra_file, missing_file])
def test_an_install_refuses_a_release_whose_checksum_is_not_the_pinned_one(site, tamper):
    first = site.publish("release A").checksum
    done = site.install(first)
    assert done.returncode == 0, done.stdout + done.stderr
    assert site.installed() == "release A"
    assert first in site.record()
    assert site.origin_is_recorded()

    second = site.publish("release B")
    pinned = second.checksum
    tamper(second)
    if tamper is extra_file:  # the pin matches the SHA256SUMS that names the extra file
        pinned = second.checksum
    done = site.install(pinned)
    assert done.returncode == 1, done.stdout + done.stderr
    assert site.installed() == "release A"
    assert first in site.record()

    good = site.publish("release B")
    done = site.install(good.checksum)
    assert done.returncode == 0, done.stdout + done.stderr
    assert site.installed() == "release B"
    assert good.checksum in site.record()
