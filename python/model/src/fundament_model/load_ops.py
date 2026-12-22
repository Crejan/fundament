"""Operations: jobs.yml, maintenance.yml, observability.yml, vulnerabilities.yml and the
observability block catalogue entries contribute."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from ._check import NAME, Check
from ._parse import named, table
from .chat import server_problems
from .entities import (
    COLLECTOR_TIERS,
    DIAG_AGENT,
    DIAG_CORE_NOUNS,
    MAINTENANCE_SCOPES,
    RECEIVER_KINDS,
    Contribution,
    Job,
    Maintenance,
    Observability,
    Receiver,
    Schedule,
    Site,
    VulnerabilityAck,
)
from .load_identity import login_of
from .mail_relay import moved_relay_problem
from .operations import active_contributions
from .params import bind, parse_specs
from .people import command_blocks
from .query import hypervisor
from .vulns import ADVISORY, FILE, PINS

WINDOW_KEYS = ("refresh", "install", "apply", "jitter")
RETENTION_KEYS = ("metrics_days", "metrics_size", "logs_days", "archive_days")
CONTRIBUTION_KEYS = ("collectors", "rules", "dashboards", "verbs", "units", "probes")


def contribution_of(c: Check, raw: Any, where: str) -> Contribution | None:
    """`observability: {collectors, rules: [{id, params}], dashboards, verbs, units, probes}`."""
    if raw is None:
        return None
    here = f"{where} observability"
    if not c.mapping(raw, here, (), CONTRIBUTION_KEYS):
        return None
    collectors = []
    for n, entry in enumerate(raw.get("collectors") or []):
        at = f"{here} collector {n}"
        if c.mapping(entry, at, ("name", "tier", "entry")):
            c.text(entry, "tier", at, choices=COLLECTOR_TIERS)
            collectors.append({k: str(entry[k]) for k in ("name", "tier", "entry")})
    rules: dict[str, dict] = {}
    for n, entry in enumerate(raw.get("rules") or []):
        at = f"{here} rule {n}"
        if c.mapping(entry, at, ("id",), ("params",)):
            pack = c.text(entry, "id", at, pattern=NAME)
            if pack:
                rules[pack] = parse_specs(c, entry.get("params"), f"{here} rule {pack}")
    probes = []
    for n, entry in enumerate(raw.get("probes") or []):
        if c.mapping(entry, f"{here} probe {n}", ("kind",), ("target", "interval")):
            probes.append(dict(entry))
    return Contribution(
        collectors=tuple(collectors), rules=rules,
        dashboards=c.names(raw, "dashboards", here, pattern=NAME),
        verbs=c.names(raw, "verbs", here, pattern=NAME),
        units=c.names(raw, "units", here), probes=tuple(probes))


def jobs_of(c: Check, data: Any) -> dict[str, Job]:
    out: dict[str, Job] = {}
    for name, raw in table(c, {"jobs": data}, "jobs", "jobs.yml"):
        where = f"job {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, ("host", "description", "command", "schedules"),
                ("runbook", "after", "idle", "stop_timeout")):
            continue
        schedules = []
        raw_schedules = raw["schedules"]
        if not isinstance(raw_schedules, list) or not raw_schedules:
            c.add(f"{where}: schedules is a non-empty list of {{on_calendar, stale_after, "
                  "timeout?, mode?}}")
            raw_schedules = []
        for n, entry in enumerate(raw_schedules):
            at = f"{where} schedule {n}"
            if c.mapping(entry, at, ("on_calendar", "stale_after"), ("timeout", "mode")):
                schedules.append(Schedule(
                    str(entry["on_calendar"]), str(entry["stale_after"]),
                    str(entry["timeout"]) if entry.get("timeout") is not None else None,
                    c.text(entry, "mode", at, default=None, pattern=NAME)))
        modes = [s.mode for s in schedules]
        if len(schedules) > 1 and (None in modes or len(set(modes)) != len(modes)):
            c.add(f"{where}: two schedules need a mode each, and each its own")
        command = c.text(raw, "command", where) or ""
        if command and not command.startswith("/"):
            c.add(f"{where}: command {command} is not an absolute path")
        out[name] = Job(
            name=name, host=c.text(raw, "host", where, pattern=NAME) or "",
            description=str(raw["description"]), command=command,
            schedules=tuple(schedules), runbook=c.text(raw, "runbook", where, default=None),
            after=c.names(raw, "after", where), idle=c.flag(raw, "idle", where),
            stop_timeout=c.text(raw, "stop_timeout", where, default=None))
    return out


def maintenance_of(c: Check, data: Any) -> Maintenance | None:
    where = "maintenance.yml"
    if data is None or not c.mapping(data, where, ("windows", "scope", "overdue_days"), (
            "exclude", "feature_updates", "tiers")):
        return None
    windows = data["windows"]
    if not c.mapping(windows, f"{where} windows", WINDOW_KEYS):
        windows = {}
    feature = data.get("feature_updates")
    if feature is not None:
        if c.mapping(feature, f"{where} feature_updates", ("classes", "reference_host")):
            feature = {"classes": c.names(feature, "classes", f"{where} feature_updates"),
                       "reference_host": c.text(feature, "reference_host",
                                                f"{where} feature_updates", pattern=NAME)}
        else:
            feature = None
    tiers = data.get("tiers")
    if tiers is not None:
        if isinstance(tiers, list) and all(isinstance(t, list) for t in tiers):
            tiers = tuple(c.names({"t": t}, "t", f"{where} tier {n}") for n, t in
                          enumerate(tiers))
        else:
            c.add(f"{where}: tiers is a list of host lists, rebooted in order")
            tiers = None
    return Maintenance(
        windows={k: str(v) for k, v in windows.items()},
        scope=c.text(data, "scope", where, choices=MAINTENANCE_SCOPES) or "security",
        exclude=c.names(data, "exclude", where),
        overdue_days=c.integer(data, "overdue_days", where, low=1) or 0,
        feature_updates=feature, tiers=tiers)


def observability_of(c: Check, data: Any) -> Observability:
    where = "observability.yml"
    empty = Observability({}, None, None, {}, {}, {}, {})
    if data is None or not c.mapping(data, where, (), (
            "alerting", "retention", "dashboard_roles", "packs", "diag")):
        return empty
    receivers: dict[str, Receiver] = {}
    alerting = data.get("alerting") or {}
    digest = runbook = None
    if c.mapping(alerting, f"{where} alerting", (), ("receivers", "digest", "relay",
                                                      "runbook_base")):
        for name, raw in table(c, alerting, "receivers", f"{where} alerting"):
            at = f"receiver {name}"
            if named(c, name, at) and c.mapping(raw, at, ("kind",), (
                    "driver", "settings", "persons", "group", "server")):
                kind = c.text(raw, "kind", at, choices=RECEIVER_KINDS)
                settings = raw.get("settings") or {}
                if not isinstance(settings, dict):
                    c.add(f"{at}: settings is a mapping")
                    settings = {}
                if kind:
                    receivers[name] = Receiver(
                        name, kind, c.text(raw, "driver", at, default=None, pattern=NAME),
                        dict(settings), c.names(raw, "persons", at),
                        c.text(raw, "group", at, default=None, pattern=NAME),
                        c.text(raw, "server", at, default=None))
        digest = alerting.get("digest")
        if digest is not None and not c.mapping(digest, f"{where} digest", ("receiver",),
                                                ("schedule",)):
            digest = None
        if alerting.get("relay") is not None:
            c.add(f"{where} alerting: {moved_relay_problem(alerting['relay'])}")
        runbook = c.text(alerting, "runbook_base", f"{where} alerting", default=None)
    retention = data.get("retention") or {}
    if not c.mapping(retention, f"{where} retention", (), RETENTION_KEYS):
        retention = {}
    roles = data.get("dashboard_roles") or {}
    if not c.mapping(roles, f"{where} dashboard_roles", (), ("admin", "editor", "viewer")):
        roles = {}
    packs = {}
    for name, raw in table(c, data, "packs", where):
        if c.mapping(raw, f"{where} pack {name}", (), ("params",)):
            packs[name] = raw.get("params") or {}
    diag = data.get("diag") or {}
    if not c.mapping(diag, f"{where} diag", (), ("identities",)):
        diag = {}
    identities = {}
    for login, raw in table(c, diag, "identities", f"{where} diag"):
        at = f"{where} diag identity {login}"
        if login_of(c, login, at) and c.mapping(raw, at, ("nouns",)):
            identities[login] = {"nouns": list(c.names(raw, "nouns", at))}
    diag = {"identities": identities} if identities else {}
    return Observability(receivers, dict(digest) if digest else None, runbook,
                         dict(retention), {k: str(v) for k, v in roles.items()}, packs,
                         dict(diag))


def _day(value: Any) -> date | None:
    return value if isinstance(value, date) and not isinstance(value, datetime) else None


def vulnerabilities_of(c: Check, data: Any) -> tuple[VulnerabilityAck, ...]:
    """vulnerabilities.yml: a list of {id, targets?, package?, reason, since, until}. An entry
    without a reason or an until is refused: nothing is accepted without a word or for good.
    Its targets are checked against the hosts and the pins in `check_ops`."""
    if data is None:
        return ()
    if not isinstance(data, list):
        c.add(f"{FILE}: a list of entries {{id, targets?, package?, reason, since, until}}, not "
              f"a {type(data).__name__}")
        return ()
    out = []
    for n, entry in enumerate(data, 1):
        where = f"{FILE} entry {n}"
        if not c.mapping(entry, where, ("id",), ("targets", "package", "reason", "since",
                                                 "until")):
            continue
        ident = c.text(entry, "id", where, pattern=ADVISORY)
        reason = entry.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            c.add(f"{where} ({ident}): no reason; say in one Markdown paragraph why the site "
                  "accepts it")
            reason = None
        since, until = _day(entry.get("since")), _day(entry.get("until"))
        if since is None:
            c.add(f"{where} ({ident}): since is the day it was accepted, a date (YYYY-MM-DD)")
        if until is None:
            c.add(f"{where} ({ident}): no until; an acknowledgement expires, give its last day "
                  "(YYYY-MM-DD)")
        elif since is not None and until < since:
            c.add(f"{where} ({ident}): until {until} is before since {since}")
        package = c.text(entry, "package", where, default=None)
        targets = c.names(entry, "targets", where)
        if ident and reason and since and until and (until >= since):
            out.append(VulnerabilityAck(ident, targets, package, reason, since, until))
    return tuple(out)


def check_ops(c: Check, site: Site) -> None:
    groups = site.identity.groups
    for job in site.jobs.values():
        if job.host not in site.hosts:
            c.add(f"job {job.name}: no such host {job.host}")
    m = site.maintenance
    if m is not None:
        for cls in (*m.exclude, *((m.feature_updates or {}).get("classes") or ())):
            if cls not in site.catalogue.classes:
                c.add(f"maintenance.yml: class {cls} is not in the catalogue")
        ref = (m.feature_updates or {}).get("reference_host")
        if ref and ref not in site.hosts:
            c.add(f"maintenance.yml: reference_host {ref} is no host")
        for tier in m.tiers or ():
            for host in tier:
                if host not in site.hosts:
                    c.add(f"maintenance.yml: tier host {host} is no host")
                elif hypervisor(site, host):
                    c.add(f"maintenance.yml: tier host {host} carries guests; the hypervisor "
                          "tier is never rebooted by the product")
    obs = site.observability
    for rec in obs.receivers.values():
        for person in rec.persons:
            if person not in site.persons:
                c.add(f"receiver {rec.name}: no person {person}")
            elif site.persons[person].mail is None:
                c.add(f"receiver {rec.name}: person {person} has no mail")
        if rec.group and rec.group not in groups:
            c.add(f"receiver {rec.name}: no identity group {rec.group}")
    c.problems += server_problems(site)
    if obs.digest and obs.digest["receiver"] not in obs.receivers:
        c.add(f"observability.yml digest: no receiver {obs.digest['receiver']}")
    for role, group in obs.dashboard_roles.items():
        if group not in groups:
            c.add(f"observability.yml dashboard_roles {role}: no identity group {group}")
    nouns = set(DIAG_CORE_NOUNS) | {v for entry in (*site.catalogue.service_types.values(),
                                                    *site.catalogue.classes.values())
                                    if entry.observability for v in entry.observability.verbs}
    agent = any(DIAG_AGENT in accounts for _, accounts in command_blocks(site))
    for login, spec in obs.diag.get("identities", {}).items():
        if login == DIAG_AGENT and not agent:
            c.add(f"observability.yml diag identity {login}: the {DIAG_AGENT} account is "
                  "inactive; policy.yml command_callers names its callers")
        elif login not in site.persons and login != DIAG_AGENT:
            c.add(f"observability.yml diag identity {login}: names no person of the site "
                  f"and is not the product's {DIAG_AGENT} account")
        unknown = [n for n in spec["nouns"] if n not in nouns]
        if unknown:
            c.add(f"observability.yml diag identity {login}: noun {', '.join(unknown)} is not "
                  f"in the diag vocabulary ({', '.join(sorted(nouns))})")
    for n, ack in enumerate(site.vulnerabilities, 1):
        for target in ack.targets:
            if target not in site.hosts and target not in PINS:
                c.add(f"{FILE} entry {n} ({ack.id}): target {target} is neither a host of the "
                      f"site nor an artifact the product pins ({', '.join(PINS)})")
    rules = {pack: specs for contribution in active_contributions(site)
             for pack, specs in contribution.rules.items()}
    for pack, params in obs.packs.items():
        if pack not in rules:
            c.add(f"observability.yml pack {pack}: no active entry ships that rule pack")
            continue
        bind(c, rules[pack], params, f"observability.yml pack {pack}")
    for pack, specs in rules.items():
        if pack not in obs.packs and any(s.required for s in specs.values()):
            bind(c, specs, {}, f"observability.yml pack {pack}")
