"""Role parameter declarations: every role's `meta/argument_specs.yml`, read in the model's
declaration form.

`make catalogue/roles` runs `fundament-catalogue-roles --out <file> <root>...` before the
tests and the wheel, so an installed package reads one catalogue file and never a collection
tree. A root holds `ansible_collections/<namespace>/<collection>/roles/<role>/`; each role's
`main` entry point is its declaration and its optional `meta/fundament.yml` names the
options that are URLs (`url`), the URLs whose
role verifies a signature over what it fetches (`signed`: http admitted, decision 51) and
the options the profile row's binding alone sets (`bound`). Every role and
collection playbook passes the role-surface check (`rolesurface`) or nothing is written.
A site's roles are read at load with `read_roles` from `<site>/collections` or the shared
directory its `site.yml site_roles` names (`loader.site_roles_root`), the same form without
the surface check, which reads site-written code the load must not stop on (`site_roles`).
A site checks its tree before merging with `fundament-catalogue-roles --site --out <file>
<site>`, which resolves that directory the same way.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from ._check import ROLE
from .errors import ModelError
from .params import url_problem
from .projected import PROJECTED
from .rolesurface import surface_problems
from .site_roles import tree_problems
from .yamlio import MAX_META_BYTES, read_yaml

# Ansible's option types and the model's: a dict with sub-options is a record, one
# without a table of names, a list of dicts rows; a float or a raw value has no model type.
# A path option is checked canonical at load: it reaches argv and file paths, where a
# leading - is an option and .. or // another file (review of fixes 3, S1).
SCALARS = {"str": "str", "path": "path", "int": "int", "bool": "bool"}
# An option becomes a host variable under its own name (profile-table.md 3.4): it carries
# its role's short name as a prefix, and never a connection, product or magic variable
# nor one the projection writes (PROJECTED).
RESERVED_PREFIXES = ("ansible_", "fundament_")
MAGIC = frozenset({"hostvars", "groups", "group_names", "inventory_hostname",
                   "inventory_hostname_short", "inventory_dir", "inventory_file", "omit",
                   "play_hosts", "playbook_dir", "role_name", "role_names", "role_uuid",
                   "role_path", "environment", "vars"})


# What a site role's `secrets` option may name: a slot key the host's scope holds,
# a provider's slot (`provider:<name>/<key>`) or a per-person slot set (`persons:<key>`).
_SECRET = re.compile(r"(provider:[a-z0-9-]+/|persons:)?[a-z0-9-]+(/[a-z0-9-]+)*")


def option_problem(role: str, option: str) -> str | None:
    """Why a role's option name cannot be a host variable, or None."""
    short = role.rpartition(".")[2]
    if option.startswith(RESERVED_PREFIXES) or option in MAGIC or option in PROJECTED:
        return (f"role {role}: option {option} would set a connection, product or magic "
                "variable")
    if not option.startswith(f"{short}_"):
        return f"role {role}: option {option} does not start with {short}_"
    return None


HEADER = ("# Built by `make catalogue/roles` from each role's meta/argument_specs.yml and\n"
          "# meta/fundament.yml; untracked, never edited.\n")


def _option(name: str, opt: Any, where: str, problems: list[str]) -> dict[str, Any] | None:
    here = f"{where} option {name}"
    if not isinstance(opt, dict):
        problems.append(f"{here}: an option is a mapping")
        return None
    kind = opt.get("type", "str")
    out: dict[str, Any]
    if opt.get("choices") is not None:
        if kind not in ("str", "int"):
            problems.append(f"{here}: choices on a {kind}; an enum is of strings or numbers")
            return None
        out = {"type": "enum", "choices": list(opt["choices"])}
    elif kind in SCALARS:
        out = {"type": SCALARS[kind]}
    elif kind == "list" and opt.get("elements") == "dict":
        out = {"type": "rows"}
    elif kind == "list":
        if opt.get("elements", "str") not in ("str", "path"):
            problems.append(f"{here}: a list of {opt['elements']}; the model's list holds "
                            "strings or mappings")
            return None
        out = {"type": "list"}
    elif kind == "dict" and opt.get("options") is not None:
        fields = {}
        for sub, spec in opt["options"].items():
            parsed = _option(sub, spec, here, problems)
            if parsed is not None:
                fields[sub] = parsed
        out = {"type": "record", "fields": fields}
    elif kind == "dict":
        out = {"type": "map"}
    else:
        problems.append(f"{here}: type {kind} has no model type (str, path, int, bool, list, "
                        "dict, choices)")
        return None
    if "default" in opt:
        out["default"] = opt["default"]
    elif not opt.get("required", False):
        problems.append(f"{here}: neither a default nor required: true; the model has no "
                        "unset optional value")
        return None
    return out


def role_entry(name: str, specs: Any, extra: Any, problems: list[str]) -> dict[str, Any]:
    """One role's `roles.yml` entry from its argument specs and meta/fundament.yml."""
    where = f"role {name}"
    main = (specs or {}).get("argument_specs", {}).get("main") if isinstance(specs, dict) \
        else None
    if not isinstance(main, dict):
        problems.append(f"{where}: meta/argument_specs.yml has no argument_specs.main")
        return {}
    params = {}
    for option, opt in (main.get("options") or {}).items():
        problem = option_problem(name, str(option))
        if problem is not None:
            problems.append(problem)
            continue
        parsed = _option(option, opt, where, problems)
        if parsed is not None:
            params[option] = parsed
    extra = extra or {}
    if not isinstance(extra, dict) or not set(extra) <= {"url", "signed", "bound", "secrets",
                                                                   "unstated"}:
        problems.append(f"{where}: meta/fundament.yml is {{url: [option], signed: [option], "
                        "bound: [option], secrets: {option: slot key}, "
                        "unstated: {option: what to state}}")
        extra = {}
    bound = extra.get("bound") or []
    for option in bound:
        if option not in params:
            problems.append(f"{where}: bound names {option}, which the role does not declare")
    secrets = extra.get("secrets") or {}
    if not isinstance(secrets, dict):
        problems.append(f"{where}: secrets is a mapping of option to slot key")
        secrets = {}
    for option, target in secrets.items():
        if not isinstance(target, str) or not _SECRET.fullmatch(target):
            problems.append(f"{where}: secrets {option}: {target!r} is a slot key of the host's "
                            "scope, provider:<name>/<key> or persons:<key>")
        if option not in params or option in bound:
            problems.append(f"{where}: secrets names {option}, which the role does not declare "
                            "or sets another way")
    options = main.get("options") or {}
    unstated = extra.get("unstated") or {}
    if not isinstance(unstated, dict):
        problems.append(f"{where}: unstated is a mapping of option to the line its refusal adds")
        unstated = {}
    for option, line in unstated.items():
        if option not in params or "default" in (options[option] or {}):
            problems.append(f"{where}: unstated names {option}, which the role does not "
                            "declare as required, without a default")
        elif not isinstance(line, str) or not line.strip() or "\n" in line:
            problems.append(f"{where}: unstated {option}: one line of text")
    for option in extra.get("url") or []:
        # Ansible has no url type: the option stays a str there and the model checks it.
        if option not in params or (options[option] or {}).get("type", "str") != "str":
            problems.append(f"{where}: url names {option}, which the role does not declare "
                            "as a str")
            continue
        params[option]["type"] = "url"
        if option in (extra.get("signed") or []):
            params[option]["signed"] = True
        if (why := url_problem(params[option].get("default", ""),
                               bool(params[option].get("signed")))) is not None:
            problems.append(f"{where}: option {option} default: {why}")
    for option in extra.get("signed") or []:
        # http is admitted only where the role verifies a signature (decision 51).
        if option not in (extra.get("url") or []):
            problems.append(f"{where}: signed names {option}, which url does not list")
    entry: dict[str, Any] = {"params": params}
    if unstated:
        entry["unstated"] = {str(k): str(v) for k, v in unstated.items()}
    if bound:
        entry["bound"] = sorted(bound)
    if secrets:
        entry["secrets"] = {str(k): str(v) for k, v in secrets.items()}
    return entry


def _hidden(path: Path, base: Path) -> bool:
    """A dot name between `base` and `path`: tooling leaves such directories, never a role."""
    return any(part.startswith(".") for part in path.relative_to(base).parts)


def _vendored(collection: Path) -> bool:
    """Installed by ansible-galaxy, which alone writes MANIFEST.json: what a release vendors
    under the product's root is no product content."""
    return (collection / "MANIFEST.json").is_file()


def _read(roots: tuple[Path, ...], problems: list[str],
          skip_vendored: bool = False) -> dict[str, tuple[Any, Path, Path]]:
    """name -> (entry, root, role directory) of every role under the roots."""
    out: dict[str, tuple[Any, Path, Path]] = {}
    for root in roots:
        base = Path(root) / "ansible_collections"
        if not base.is_dir():
            problems.append(f"{root}: no ansible_collections directory")
            continue
        for meta in sorted(base.glob("*/*/roles/*/meta/argument_specs.yml")):
            role_dir = meta.parent.parent
            if _hidden(meta, base):
                continue
            namespace, collection = role_dir.parts[-4], role_dir.parts[-3]
            if skip_vendored and _vendored(role_dir.parent.parent):
                continue
            name = f"{namespace}.{collection}.{role_dir.name}"
            if not ROLE.fullmatch(name):
                problems.append(f"{role_dir}: {name} is not a collection role name "
                                "<namespace>.<collection>.<role> (lowercase, digits, _)")
                continue
            extra_path = role_dir / "meta" / "fundament.yml"
            try:
                extra = (read_yaml(extra_path, MAX_META_BYTES) if extra_path.is_file()
                         else None)
                specs = read_yaml(meta, MAX_META_BYTES)
                out[name] = (role_entry(name, specs, extra, problems), Path(root), role_dir)
            except (AttributeError, TypeError, ValueError) as exc:  # a shape role_entry assumes
                problems.append(f"{role_dir}/meta: malformed ({type(exc).__name__}: {exc})")
    return out


def read_roles(*roots: Path, skip_vendored: bool = False) -> dict[str, Any]:
    """Every role's declaration under the roots, by fully qualified name: its argument specs
    and meta/fundament.yml alone, data only; raises ModelError."""
    problems: list[str] = []
    out = _read(roots, problems, skip_vendored)
    if problems:
        raise ModelError(problems)
    return {name: entry for name, (entry, _, _) in out.items()}


def collect(*roots: Path, skip_vendored: bool = True) -> dict[str, Any]:
    """`read_roles` plus the role-surface check over every role and collection playbook; a
    site's tree (`skip_vendored` false) gets no pass for carrying a manifest."""
    problems: list[str] = []
    out = _read(roots, problems, skip_vendored)
    for name, (_, root, role_dir) in out.items():
        problems += surface_problems(root, role_dir, name)
    for root in roots:
        base = Path(root) / "ansible_collections"
        for playbook in sorted(base.glob("*/*/playbooks/*.yml")):
            if not _hidden(playbook, base) and not (
                    skip_vendored and _vendored(playbook.parent.parent)):
                problems += surface_problems(Path(root), playbook, None)
    if problems:
        raise ModelError(problems)
    return {name: entry for name, (entry, _, _) in out.items()}


def render(roles: dict[str, Any]) -> str:
    return HEADER + yaml.safe_dump(roles, sort_keys=True, default_flow_style=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fundament-catalogue-roles",
        description="Read every role's argument specs into a catalogue roles.yml.")
    parser.add_argument("--site", action="store_true",
                        help="the roots are site directories: their roles directory "
                             "(collections/ or site_roles), with the tree check")
    parser.add_argument("--out", required=True, type=Path, help="the roles.yml to write")
    parser.add_argument("roots", nargs="+", type=Path,
                        help="directories holding ansible_collections/, or sites with --site")
    args = parser.parse_args(argv)
    try:
        roots = list(args.roots)
        if args.site:
            from .loader import site_roles_root  # the loader imports this module

            roots = [site_roles_root(site) for site in roots]
            if problems := [p for r in roots for p in tree_problems(r)]:
                raise ModelError(problems)
        text = render(collect(*roots, skip_vendored=not args.site))
    except ModelError as exc:
        print(exc, file=sys.stderr)
        return 1
    if not args.out.is_file() or args.out.read_text() != text:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    return 0
