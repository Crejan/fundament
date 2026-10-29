"""The host core library of fundament: mechanism every host program shares, stdlib only.

Exports, resolved lazily (importing the package loads no submodule; asking for `run`
loads `process` only, so a login hook neither loads TLS nor fails because one module
cannot be imported):

| name | module |
|---|---|
| UNIT_ENV, BUILD_ENV, TEMP_PREFIX, METRIC_PREFIX, SYSTEM_PATH | names |
| NO_DEFAULT | _missing |
| which, run, Result, TIMED_OUT, NOT_RUN, REAP_GRACE_SEC | process |
| tool, Tool, CommandFailed | query |
| env, load_settings, SettingsError | settings |
| journal | log |
| syslog_journal | syslogger |
| atomic_write | files |
| lock, Lock, LockBusy, EXIT_BUSY | locks |
| metric, Metric, render_metrics, write_metrics, parse_metrics | metrics |
| http_request, HttpResponse | http |
| serve, Handler | server |
| x509, zfs, restic, backup, updates, disks, identity | (namespaces) |
"""

from importlib import import_module
from importlib.metadata import PackageNotFoundError, version

_EXPORTS: dict[str, str | None] = {
    "UNIT_ENV": "names",
    "BUILD_ENV": "names",
    "TEMP_PREFIX": "names",
    "METRIC_PREFIX": "names",
    "SYSTEM_PATH": "names",
    "NO_DEFAULT": "_missing",
    "which": "process",
    "run": "process",
    "Result": "process",
    "TIMED_OUT": "process",
    "NOT_RUN": "process",
    "REAP_GRACE_SEC": "process",
    "tool": "query",
    "Tool": "query",
    "CommandFailed": "query",
    "env": "settings",
    "load_settings": "settings",
    "SettingsError": "settings",
    "journal": "log",
    "syslog_journal": "syslogger",
    "atomic_write": "files",
    "lock": "locks",
    "Lock": "locks",
    "LockBusy": "locks",
    "EXIT_BUSY": "locks",
    "metric": "metrics",
    "Metric": "metrics",
    "render_metrics": "metrics",
    "write_metrics": "metrics",
    "parse_metrics": "metrics",
    "http_request": "http",
    "HttpResponse": "http",
    "serve": "server",
    "Handler": "server",
    "x509": None,
    "zfs": None,
    "restic": None,
    "backup": None,
    "updates": None,
    "disks": None,
    "identity": None,
}
__all__ = list(_EXPORTS)

try:
    __version__ = version("fundament-host")
except PackageNotFoundError:  # imported from the source tree before `uv sync` installed it
    __version__ = "0+source"


def __getattr__(name: str):
    try:
        module_name = _EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    if module_name is None:
        value = import_module(f"{__name__}.{name}")
    else:
        value = getattr(import_module(f"{__name__}.{module_name}"), name)
    globals()[name] = value
    return value
