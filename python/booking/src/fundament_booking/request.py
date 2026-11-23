"""The request TOML a user writes, and what it may say.

Strict on purpose: `extra="forbid"` turns a typo into a message naming the key
rather than a booking that quietly ignores half of what was asked for. Every
refusal here is read by somebody at a terminal, which is why this half is
Pydantic and not a hand-rolled dict check.
"""

from __future__ import annotations

import re
import tomllib

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .errors import RequestError

JOB_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,23}$")


def check_job_name(name: str) -> str:
    """The one resolved booking name: `--name` if given, else the file's."""
    name = (name or "").strip()
    if not name:
        raise RequestError(
            'the booking needs a name: set name = "..." in the request file, '
            "or pass --name to `fundament-booking job create`")
    if not JOB_NAME_RE.match(name):
        raise RequestError(
            "a booking name is 1-24 letters, digits, - or _: it becomes part "
            "of the instance name and the handle for `fundament-booking job rm "
            "<name>`")
    return name

_DURATION_RE = re.compile(r"^\s*(\d+)\s*([smhd])\s*$")
_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_TYPE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_REGION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$")
_UUIDISH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
# A flat volume mount name may contain anything the plan and the node runner
# can carry unharmed: no "/" (it must stay one path component under /mnt/),
# no control character (the plan is a TAB/newline-delimited text file: a TAB
# or newline inside the name would shift or split its field; the runner's
# `read` and its quoting are otherwise fine with any other byte, including a
# space). "." and ".." are rejected separately below - a flat name is never a
# directory reference. Non-ASCII is fine: the ext4 label mount_label() cuts
# from it is purely cosmetic.
_FLAT_MOUNT_RE = re.compile(r"^/mnt/([^/\x00-\x1f\x7f]{1,64})$")

MIN_MAX_WAIT_SECONDS = 60
MAX_MAX_WAIT_SECONDS = 14 * 24 * 3600
MAX_STARTUP_SCRIPT_BYTES = 64 * 1024

# The instance name leads with the owner and the node reads ownership out of it,
# so an owner that fails here books an instance nothing can attribute. Lab
# accounts are lowercase letters only - which also keeps the hostname scheme
# unambiguous, since neither a digit nor a `-` can belong to the owner.

def parse_duration(text: str) -> int:
    """Parse `30s`, `45m`, `8h`, `2d` into seconds. A bare number is refused."""
    if not isinstance(text, str):
        raise RequestError('duration must be a quoted string like "8h"')
    m = _DURATION_RE.match(text)
    if not m:
        raise RequestError(
            f"invalid duration {text!r}; use a number and one of s, m, h, d "
            '(e.g. "8h")'
        )
    return int(m.group(1)) * _DURATION_UNITS[m.group(2)]


def looks_like_image_id(value: str) -> bool:
    return bool(_UUID_RE.match(value or ""))


_TRIPLE = "'" * 3


def request_skeleton(hw=(), vol=(), share=(), region=(), max_wait="8h",
                     name="", script_body="", owner="") -> str:
    """The `job toml` starter file, built from the same flags on both
    frontends. It carries commented guidance around the uncommented
    essentials, and a request parses fine with the comments left in - so the
    output is submittable as is, which is what `job toml | job create`
    relies on. Raises RequestError, which the CLI and the bot each render
    their own way. `owner` is the requesting user: their home volume is the
    one named `home` or `home-<anything>` after the `<owner>-` prefix."""
    def mount_for(ref: str, block: str) -> str:
        if block == "volumes":
            if owner:
                stem = ref.removeprefix(owner + "-")
                if stem == "home" or stem.startswith("home-"):
                    return f"/home/{owner}"
            else:
                head, _, rest = ref.partition("-")
                if rest == "home" or rest.startswith("home-"):
                    return f"/home/{head}"
        return "/mnt/" + ref

    if script_body and _TRIPLE in script_body:
        raise RequestError("the startup script contains a triple quote and "
                           "cannot be embedded as a TOML literal")
    lines = []
    if region:
        lines.append("regions = [" + ", ".join(f'"{r}"' for r in region) + "]")
    else:
        lines.append('# regions = ["FIN-01", "FIN-02"]   # omit = any region')
    lines.append(f'max_wait = "{max_wait}"')
    if name:
        lines.append(f'name = "{name}"   # default; `job create --name` wins')
    else:
        lines.append('# name = "resnet-training"   # default; '
                     '`job create --name` wins')
    for entry in hw or ["CPU.4V.16G"]:
        lines += ["", "[[hardware]]", f'type = "{entry}"']
    for block, entries in (("volumes", vol), ("shares", share)):
        for entry in entries:
            ref, colon, mount = entry.partition(":")
            if looks_like_image_id(ref):
                if not colon:
                    raise RequestError(f"{ref} is an id; give the mount point "
                                       f"as {ref}:/mnt/...")
                ref_line = f'id = "{ref}"'
            else:
                ref_line = f'name = "{ref}"'
            lines += ["", f"[[{block}]]", ref_line,
                      f'mount_point = "{mount if colon else mount_for(ref, block)}"']
    lines.append("")
    if not vol:
        lines += [
            "# Block volumes attached at create time, mounted at mount_point on",
            "# every boot. EXACTLY ONE of name or id per entry.",
            '# [[volumes]]',
            '# name = "scratch-ml"',
            '# mount_point = "/mnt/scratch-ml"',
            "",
        ]
    if not share:
        lines += [
            "# NFS shares, mounted at mount_point on every boot. Same rule:",
            "# one of name or id.",
            '# [[shares]]',
            '# name = "datasets"',
            '# mount_point = "/mnt/datasets"',
            "",
        ]
    lines += [
        "# A startup script runs on EVERY boot, as you, in your home; it must",
        "# be idempotent. The booking is not ready until its first run ends.",
    ]
    if script_body:
        lines += ["[startup]", "script = " + _TRIPLE,
                  script_body.rstrip("\n"), _TRIPLE, ""]
    else:
        lines += ['# [startup]', '# script = """', '# #!/bin/bash',
                  '# set -euo pipefail', '# """', ""]
    return "\n".join(lines) + "\n"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HardwareAlternative(_Strict):
    """One acceptable shape. Alternatives are tried in the order written."""

    instance_type: str = ""
    type: str = ""  # shorthand for instance_type

    @model_validator(mode="after")
    def _merge_and_check(self) -> HardwareAlternative:
        if self.type:
            if self.instance_type:
                raise RequestError("a [[hardware]] entry gives type or "
                                   "instance_type, not both")
            self.instance_type, self.type = self.type, ""
        if not self.instance_type:
            raise RequestError('a [[hardware]] entry needs type = "..."')
        if not _TYPE_RE.match(self.instance_type):
            raise RequestError(
                f"instance_type {self.instance_type!r} is not a valid Verda "
                "type code")
        return self


class Attachment(_Strict):
    mount_point: str = Field(min_length=1, max_length=255)

    @field_validator("mount_point")
    @classmethod
    def _check_mount(cls, v: str) -> str:
        if not v.startswith("/") or "\x00" in v or "\n" in v:
            raise RequestError(f"mount_point {v!r} must be an absolute path")
        return v.rstrip("/") or "/"


class VolumeRequest(Attachment):
    """mount_point is where the booking-startup runner mounts the volume, and
    formats it on first use: `/home/<you>` or a flat `/mnt/<name>`."""

    volume_id: str = ""
    id: str = ""  # shorthand for volume_id
    name: str = ""

    @model_validator(mode="after")
    def _exactly_one(self) -> VolumeRequest:
        if self.id:
            if self.volume_id:
                raise RequestError("a [[volumes]] entry gives id or volume_id, "
                                   "not both")
            self.volume_id, self.id = self.id, ""
        _check_reference(self.volume_id, self.name, "[[volumes]]", "id")
        return self

    @field_validator("mount_point")
    @classmethod
    def _node_mountable(cls, v: str) -> str:
        flat = _FLAT_MOUNT_RE.match(v)
        home = re.match(r"^/home/[A-Za-z0-9_][A-Za-z0-9_-]{0,31}$", v)
        if home or (flat and flat.group(1) not in (".", "..")):
            return v
        raise RequestError(
            f"volume mount_point {v!r} is not something a node can mount: "
            "use /home/<you> or a flat /mnt/<name> with no / and no control "
            "characters, and not . or ..")

    @property
    def reference(self) -> str:
        return self.volume_id or f"name {self.name!r}"


class ShareRequest(Attachment):
    """An NFS share. A share is a volume of type NVMe_Shared, so it resolves
    through the same volume listing; the block stays separate because a share is
    mounted over NFS instead of attached as a disk."""

    share_id: str = ""
    id: str = ""  # shorthand for share_id
    name: str = ""

    @model_validator(mode="after")
    def _exactly_one(self) -> ShareRequest:
        if self.id:
            if self.share_id:
                raise RequestError("a [[shares]] entry gives id or share_id, "
                                   "not both")
            self.share_id, self.id = self.id, ""
        _check_reference(self.share_id, self.name, "[[shares]]", "id")
        return self

    @property
    def reference(self) -> str:
        return self.share_id or f"name {self.name!r}"


def _check_reference(ident: str, name: str, block: str, id_field: str) -> None:
    if bool(ident) == bool(name):
        raise RequestError(f"a {block} entry needs exactly one of {id_field} or name")
    if ident and not _UUIDISH_RE.match(ident):
        raise RequestError(f"{id_field} {ident!r} is not a valid identifier")
    if name and ("\x00" in name or "\n" in name or len(name) > 128):
        raise RequestError(f"name {name!r} is not a usable volume name")


class Startup(_Strict):
    """The startup script, inline. The service copies it onto the instance once
    it answers SSH and installs a unit that runs it on every boot, so it must be
    idempotent."""

    script: str = ""
    # Accepted in the schema so the refusal can explain itself: the CLI inlines
    # the file BEFORE submission, reading it as the caller. The service must
    # never open a caller-named path - it can read its own credentials.
    script_file: str = ""

    @model_validator(mode="after")
    def _no_paths_here(self) -> Startup:
        if self.script_file:
            raise RequestError(
                "startup.script_file is read on your machine by `fundament-booking "
                "job create` and inlined before submission; the service never "
                "opens paths. Use the CLI, or inline the script.")
        return self

    @field_validator("script")
    @classmethod
    def _check_script(cls, v: str) -> str:
        if "\x00" in v:
            raise RequestError("startup script must not contain a NUL byte")
        if len(v.encode()) > MAX_STARTUP_SCRIPT_BYTES:
            raise RequestError(
                f"startup script exceeds {MAX_STARTUP_SCRIPT_BYTES} bytes")
        return v


class BookingRequest(_Strict):
    # A DEFAULT, overridden by `fundament-booking job create --name`, so one file can
    # book several machines. op_put enforces that the resolved name is there
    # and writes it back here, which is why the field itself is optional.
    name: str = ""
    hardware: list[HardwareAlternative] = Field(min_length=1, max_length=8)
    regions: list[str] = Field(default_factory=list)
    max_wait: str = "8h"
    volumes: list[VolumeRequest] = Field(default_factory=list)
    shares: list[ShareRequest] = Field(default_factory=list)
    startup: Startup = Field(default_factory=Startup)
    # Operator-only override: clone THIS volume id instead of the hardware map's
    # (for testing a fresh image). op_put rejects it for a non-root caller, and
    # the operator owns matching it to the requested hardware.
    image: str = ""

    @field_validator("name")
    @classmethod
    def _check_name(cls, v: str) -> str:
        return check_job_name(v) if v.strip() else ""

    @field_validator("regions")
    @classmethod
    def _check_regions(cls, v: list[str]) -> list[str]:
        for r in v:
            if not _REGION_RE.match(r):
                raise RequestError(f"region {r!r} is not a valid Verda location code")
        if len(set(v)) != len(v):
            raise RequestError("the same region is listed twice")
        return v

    @model_validator(mode="after")
    def _check_whole(self) -> BookingRequest:
        seconds = parse_duration(self.max_wait)
        if not MIN_MAX_WAIT_SECONDS <= seconds <= MAX_MAX_WAIT_SECONDS:
            raise RequestError(
                f"max_wait must be between {MIN_MAX_WAIT_SECONDS}s and "
                f"{MAX_MAX_WAIT_SECONDS // 86400}d"
            )
        mounts = [a.mount_point for a in list(self.volumes) + list(self.shares)]
        if len(set(mounts)) != len(mounts):
            raise RequestError("the same mount_point is used more than once")
        types = [h.instance_type for h in self.hardware]
        if len(set(types)) != len(types):
            raise RequestError("the same instance_type is listed twice in [[hardware]]")
        if self.image and not looks_like_image_id(self.image):
            raise RequestError(f"image override {self.image!r} is not a volume id")
        return self

    @property
    def max_wait_seconds(self) -> int:
        return parse_duration(self.max_wait)


def _first_error(exc: Exception) -> str:
    """Flatten a Pydantic error into the one line a CLI user should read."""
    items = exc.errors() if hasattr(exc, "errors") else []
    if not items:
        return str(exc)
    first = items[0]
    loc = ".".join(str(p) for p in first.get("loc", ()))
    msg = first.get("msg", "invalid value")
    for prefix in ("Value error, ", "Assertion failed, "):
        msg = msg[len(prefix):] if msg.startswith(prefix) else msg
    return f"{loc}: {msg}" if loc else msg


def load_request(text: str) -> BookingRequest:
    """Parse request TOML into a validated BookingRequest, or raise RequestError."""
    if "\x00" in text:
        raise RequestError("the request contains a NUL byte")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RequestError(f"not valid TOML: {exc}") from exc
    try:
        return BookingRequest.model_validate(data)
    except RequestError:
        raise
    except Exception as exc:
        raise RequestError(_first_error(exc)) from exc
