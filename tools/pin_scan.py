#!/usr/bin/env python3
"""Report every fetch of an artifact that no sha256 pins: the check of
invariants/every_fetched_artifact_is_pinned_by_digest.md.

    pin_scan.py [--root DIR]

A static scan of the roles and playbooks of the collections and of the product's own fetching
code (python/, tools/, a role's files/ programs). One line per hit, `pins: <file>:<line>: <what
is fetched>: <why it counts>`, then a count. A hit is reported only: the exit code is 0 whatever
the scan finds, and so it is where a file cannot be read (that is said in a `not scanned` line).

What counts, in a task file:
  - get_url without a checksum, or whose checksum is left out where the site states no digest
    (`omit`), or comes from a role variable that is empty by default with nothing in the role that
    stops on it;
  - uri writing a response to `dest`, unarchive of a URL, apt or package of a URL, pip of a URL
    (none of them takes a checksum);
  - uri that fetches text a `copy` then writes (an apt key), where no assert of the file compares
    its sha256, or one that applies only where a digest is stated;
  - a caller of fundament.linux.apt_source that names a key URL without a key sha256;
  - a command that runs curl, wget or git clone, or pipes into a shell;
  - git by anything but a 40 digit commit id (a tag is no digest).
In Python: urlopen or open_url in a function that writes what it read to a file, urlretrieve,
and a curl, wget or git clone call, in a function that compares no sha256 or sha512 (a checksum
file and its signature included), or that compares one only `if sha256 and ...`. A urlopen whose
answer is only read (a query of the site's own service, a vendoring tool that makes the pin) is no
fetch of an artifact.

A URL on this host (localhost, 127.0.0.1) is the site's own service, not a fetch from outside.

Runs in the project environment (it reads YAML with PyYAML), unlike the programs of tools/ that
run before one exists: `uv run --locked python tools/pin_scan.py`.
"""

from __future__ import annotations

import argparse
import ast
import functools
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = "collections/ansible_collections/fundament"
TASK_DIRS = ("tasks", "handlers", "playbooks")
LOCAL = re.compile(r"//(localhost|127\.0\.0\.1|\[::1\])([:/]|$)")
COMMIT = re.compile(r"[0-9a-f]{40}")
SHELL_PIPE = re.compile(r"\|\s*(sudo\s+)?(ba|z|da)?sh\b")
FETCHER = re.compile(r"(^|[\s;|&(])(curl|wget)\s")
GIT_CLONE = re.compile(r"\bgit\s+clone\b")
VARIABLE = re.compile(r"^\s*\{\{\s*([A-Za-z_]\w*)\s*\}\}\s*$")
NAME = re.compile(r"[A-Za-z_]\w*")


class Loader(yaml.CSafeLoader):
    """Every mapping carries its line as `__line__`."""


def _mapping(loader: Loader, node: yaml.MappingNode, deep: bool = False) -> dict:
    mapping = yaml.CSafeLoader.construct_mapping(loader, node, deep)
    mapping["__line__"] = node.start_mark.line + 1
    return mapping


Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


class Report:
    def __init__(self, root: Path):
        self.root = root
        self.hits: list[str] = []
        self.unread: list[str] = []

    def hit(self, path: Path, line: int, what: str, why: str) -> None:
        self.hits.append(f"pins: {path.relative_to(self.root)}:{line}: {what}: {why}")

    def not_scanned(self, path: Path, reason: str) -> None:
        self.unread.append(f"pins: not scanned: {path.relative_to(self.root)}: {reason}")


def load(path: Path):
    return yaml.load(path.read_text(), Loader=Loader)  # noqa: S506  # SafeLoader subclass


def short(module: str) -> str:
    return module.rsplit(".", 1)[-1]


def tasks_of(block):
    """Every task of a list, the nested blocks and the plays' task lists too."""
    for item in block if isinstance(block, list) else []:
        if not isinstance(item, dict):
            continue
        for key in ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks", "handlers"):
            yield from tasks_of(item.get(key))
        yield item


def walk_names(value) -> str:
    """The text of every string below a value, for a search by word."""
    if isinstance(value, dict):
        return " ".join(walk_names(v) for k, v in value.items() if k != "__line__")
    if isinstance(value, list):
        return " ".join(walk_names(v) for v in value)
    return "" if value is None else str(value)


class Role:
    """What a task of a role can be resolved against: its defaults and vars, and the variables
    its asserts and fails stop on."""

    def __init__(self, directory: Path | None):
        self.values: dict = {}
        self.guarded: set[str] = set()
        if directory is None:
            return
        for name in ("defaults", "vars"):
            file = directory / name / "main.yml"
            if file.is_file():
                data = load(file)
                if isinstance(data, dict):
                    self.values.update({k: v for k, v in data.items() if k != "__line__"})
        for file in sorted((directory / "tasks").rglob("*.yml")):
            for task in tasks_of(load(file)):
                modules = {short(k) for k in task}
                if "assert" in modules:
                    body = next(v for k, v in task.items() if short(k) == "assert")
                    self.guarded.update(NAME.findall(walk_names(body.get("that"))))
                if "fail" in modules:
                    self.guarded.update(NAME.findall(str(task.get("when", ""))))

    def resolve(self, expression) -> object:
        """The value a bare `{{ name }}` has in the role's defaults and vars, or None."""
        match = VARIABLE.match(str(expression))
        return self.values.get(match.group(1)) if match else None


@functools.cache
def role_at(directory: Path | None) -> Role:
    return Role(directory)


def role_of(path: Path) -> Path | None:
    parts = path.parts
    if "roles" in parts:
        index = len(parts) - 1 - parts[::-1].index("roles")
        return Path(*parts[: index + 2])
    return None


def arguments(module_value) -> dict:
    return module_value if isinstance(module_value, dict) else {}


def checksum_reason(args: dict, role: Role) -> str | None:
    checksum = args.get("checksum")
    if checksum in (None, ""):
        return "no checksum"
    text = str(checksum)
    if re.search(r"\bomit\b", text):
        return "the checksum is left out where no digest is stated"
    expression = "".join(re.findall(r"\{\{(.*?)\}\}", text, re.S))
    if re.search(r"\bor\b|default\(", expression):
        return None
    for name in NAME.findall(expression):
        if role.values.get(name, "x") in ("", None) and name not in role.guarded:
            return (f"the checksum comes from {name}, empty by default, and nothing in the "
                    "role stops on it")
    return None


def items(value) -> list:
    return value if isinstance(value, list) else [value]


def git_reason(args: dict, role: Role) -> tuple[str, str] | None:
    version = str(args.get("version", ""))
    resolved = role.resolve(version)
    shown = str(resolved) if resolved is not None else version
    if COMMIT.fullmatch(shown):
        return None
    what = f"{args.get('repo')} at {shown}"
    if resolved is None and VARIABLE.match(version):
        return what, "git by a ref the scan cannot read, a commit id is not shown"
    return what, "git by a tag or branch, not by a commit id"


def command_reason(text: str) -> str | None:
    if LOCAL.search(text):
        return None
    if FETCHER.search(text):
        return "a command fetches with curl or wget, no digest check"
    if GIT_CLONE.search(text) and not COMMIT.search(text):
        return "a command clones by a name, not by a commit id"
    if SHELL_PIPE.search(text):
        return "a command pipes into a shell"
    return None


def apt_source_reason(task: dict, args: dict, role: Role) -> tuple[str, str] | None:
    given = {**arguments(task.get("vars")), **arguments(args.get("vars"))}
    if not given.get("apt_source_key_url"):
        return None
    pin = given.get("apt_source_key_sha256")
    named = VARIABLE.match(str(pin))
    empty = pin in (None, "") or (named and named.group(1) in role.values
                                  and role.resolve(pin) in ("", None))
    if not empty:
        return None
    return str(given["apt_source_key_url"]), "apt_source takes a key URL with no key sha256"


def key_text_reason(asserts_sha: list[dict]) -> str | None:
    if not asserts_sha:
        return "uri fetches text that is written, no assert compares its sha256"
    if all("sha" in str(t.get("when", "")) for t in asserts_sha):
        return "the text's sha256 is compared only where a digest is stated"
    return None


def scan_task_file(path: Path, report: Report) -> None:
    try:
        tasks = list(tasks_of(load(path)))
    except (OSError, yaml.YAMLError) as failed:
        report.not_scanned(path, str(failed).splitlines()[0])
        return
    role = role_at(role_of(path))
    asserts_sha = [t for t in tasks if any(short(k) == "assert" for k in t)
                   and re.search(r"hash\(['\"]sha256['\"]\)", walk_names(t))]
    writes = any(short(k) in ("copy", "template") for t in tasks for k in t)
    for task in tasks:
        line = task.get("__line__", 0)
        for key, value in task.items():
            module, args = short(key), arguments(value)
            url = str(args.get("url", ""))
            found: list[tuple[str, str]] = []
            if module == "get_url" and (reason := checksum_reason(args, role)):
                found.append((url, f"get_url: {reason}"))
            elif module == "uri" and not LOCAL.search(url):
                if "dest" in args:
                    found.append((url, "uri writes the response to a file and has no checksum"))
                elif args.get("return_content") and writes and "key" in url.lower():
                    if reason := key_text_reason(asserts_sha):
                        found.append((url, reason))
            elif module == "unarchive" and "://" in str(args.get("src", "")):
                found.append((str(args["src"]), "unarchive of a URL, which has no checksum"))
            elif module == "git" and (reason := git_reason(args, role)):
                found.append(reason)
            elif module in ("apt", "package", "dnf", "yum", "pip"):
                for field in ("deb", "name"):
                    found += [(str(i), f"{module} of a URL, which has no checksum here")
                              for i in items(args.get(field)) if "://" in str(i)]
            elif module in ("command", "shell", "script", "raw"):
                text = walk_names(value)
                if reason := command_reason(text):
                    found.append((text.strip()[:80], reason))
            elif module in ("include_role", "import_role") \
                    and "apt_source" in str(args.get("name")):
                if reason := apt_source_reason(task, args, role):
                    found.append(reason)
            for what, why in found:
                report.hit(path, line, what, why)


def call_name(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def function_spans(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node
    yield tree


def fetches(node: ast.AST):
    for call in ast.walk(node):
        if not isinstance(call, ast.Call):
            continue
        if call_name(call) in ("urlopen", "urlretrieve", "open_url"):
            yield call, "urllib fetch"
        elif call_name(call) in ("run", "call", "check_call", "check_output", "Popen") \
                and call.args and isinstance(call.args[0], ast.List):
            words = [e.value for e in call.args[0].elts if isinstance(e, ast.Constant)]
            if words[:1] in (["curl"], ["wget"]):
                yield call, f"{words[0]} fetch"
            elif words[:2] == ["git", "clone"]:
                yield call, "git clone"


def writes_a_file(node: ast.AST) -> bool:
    return any(isinstance(c, ast.Call)
               and call_name(c) in ("copyfileobj", "write_bytes", "write", "urlretrieve")
               for c in ast.walk(node))


def compares_sha256(node: ast.AST) -> str | None:
    """None where the function touches no sha256 or sha512 (a checksum file's name included);
    `optional` where the check hangs on a pin being given; `yes` otherwise."""
    touched = False
    for part in ast.walk(node):
        if isinstance(part, ast.Name):
            text = part.id
        elif isinstance(part, ast.Attribute):
            text = part.attr
        elif isinstance(part, ast.Constant) and isinstance(part.value, str):
            text = part.value
        else:
            continue
        touched = touched or "sha256" in text.lower() or "sha512" in text.lower()
    if not touched:
        return None
    for part in ast.walk(node):
        if isinstance(part, ast.If) and isinstance(part.test, ast.BoolOp) \
                and isinstance(part.test.op, ast.And):
            first = part.test.values[0]
            if isinstance(first, ast.Name) and "sha" in first.id.lower():
                return "optional"
    return "yes"


def scan_python(path: Path, report: Report) -> None:
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError) as failed:
        report.not_scanned(path, str(failed))
        return
    seen: set[int] = set()
    # The innermost function first, so a fetch is judged by the function that makes it.
    for scope in sorted(function_spans(tree), key=lambda n: -getattr(n, "lineno", 0)):
        inner = [(c, why) for c, why in fetches(scope) if id(c) not in seen]
        verdict, stores = compares_sha256(scope), writes_a_file(scope)
        for call, why in inner:
            seen.add(id(call))
            if why == "urllib fetch" and not stores:
                continue
            if verdict is None:
                report.hit(path, call.lineno, why, "the function compares no sha256")
            elif verdict == "optional":
                report.hit(path, call.lineno, why, "the sha256 is compared only where one is given")


def scan(root: Path) -> Report:
    report = Report(root)
    namespace = root / NAMESPACE
    if namespace.is_dir():
        for path in sorted(namespace.rglob("*.yml")):
            if set(path.relative_to(namespace).parts) & set(TASK_DIRS):
                scan_task_file(path, report)
        python_files = [*namespace.rglob("files/*.py"), *namespace.rglob("plugins/**/*.py")]
    else:
        python_files = []
    for top in ("python", "tools"):
        python_files += [p for p in (root / top).rglob("*.py")
                         if not {".venv", "tests", "__pycache__"} & set(p.parts)]
    for path in sorted(python_files):
        scan_python(path, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help="the checkout to scan")
    args = parser.parse_args(argv)
    report = scan(args.root)
    for line in [*report.unread, *report.hits]:
        print(line, flush=True)
    print(f"pins: {len(report.hits)} fetch(es) no sha256 pins, reported only: nothing is held"
          + (f"; {len(report.unread)} file(s) not scanned" if report.unread else ""), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
