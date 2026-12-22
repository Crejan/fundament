---
id: a-chat-server-registers-at-the-vendors-push-service-only-where-the-site-states-it
title: A chat server registers at the vendor's push service and accepts its terms only where the site states it
date: 2026-12-22
status: accepted
---

# A chat server registers at the vendor's push service and accepts its terms only where the site states it

## Context

The `zulip` role ran the installer with `--push-notifications --agree-to-terms-of-service` on every
site, with no input and no site word. Every install therefore:

- accepted the vendor's Terms of Service in the name of the site's administrator address, a binding
  contract with a US company with binding arbitration and a class action waiver, and with the
  vendor's right to suspend the service at its sole discretion;
- registered the server at the vendor's push service (`https://push.zulipchat.com`) with its public
  name and that address;
- switched on an hourly upload of organisation metadata and, because the installer turns it on with
  push unless told otherwise, of usage statistics;
- made a site of more than ten users a paying customer of the vendor, or a site without mobile
  notifications.

No site had stated any of it, and the product kept no record of the choice. Read in the pinned
installer tarball `zulip-server-12.1.tar.gz` (sha256 as the role pins it; fetched 2026-12-22 to read
only, never run):

- Without either flag the installer defaults to `--no-push-notifications`
  (`scripts/lib/install:235-237`). `--push-notifications` without `--no-submit-usage-statistics`
  also writes `ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS = True` (`scripts/lib/install:242-251`,
  `595-606`). `--agree-to-terms-of-service` skips the prompt that says what is shared
  (`scripts/lib/install:259-300`), and the installer then runs `manage.py register_server`
  (`scripts/lib/install:733-747`; a failure there is only a warning).
- `register_server` sends `zulip_org_id`, `zulip_org_key`, the hostname (`EXTERNAL_HOST`) and the
  contact address (`ZULIP_ADMINISTRATOR`), then one upload of the basic metadata
  (`zerver/management/commands/register_server.py`). It refuses to run while
  `ZULIP_SERVICE_PUSH_NOTIFICATIONS` is not `True`, and it keeps no local record of the registration.
- Afterwards a cron job (`puppet/zulip/manifests/app_frontend_once.pp`, minute 5 of every hour) runs
  `update_analytics_counts`, which, where the upload level is above none, sleeps a skew of 0 to 599
  seconds taken from a hash of the server's organisation id (`analytics/management/commands/update_analytics_counts.py`)
  and then calls `send_server_data_to_push_bouncer`: the attempt of one server comes at a fixed time
  after minute 5, up to minute 15. With both service settings off the level is none and the job
  neither sleeps nor sends. With push on the upload level is `BILLING`: per organisation
  its id, uuid, host, url, name, type, creation date, authentication methods, the server's version
  and the audit rows of user creation, activation, deactivation and role changes
  (`zerver/lib/remote_server.py`). With the statistics setting on as well it is `ALL`: the message
  counts by client and integration and the active users at 1, 7 and 15 days
  (`zproject/computed_settings.py:126-135`, `166-169`).
- Per notification, in 12.1, the end-to-end protocol sends only ciphertext, timing, size and
  priority. An app that does not speak it gets the legacy protocol: content, sender name and avatar,
  recipient, channel and topic in clear through the vendor, unless the organisation setting
  `require_e2ee_push_notifications` (`zerver/models/realms.py:205`, default false) is on.

## Decision

Accepted by the operator on 2026-12-22 with the change that builds it. The form is the operator's:
one site value whose name states both things, because fundament accepting the terms is what makes the
install automatable, the user sets the flag to true on purpose, and where it is not set the step stops
and points at the flag and the terms.

1. The role never accepts a vendor's terms and never registers a site's server anywhere unless the
   site states it, and it has no silent default either way. Two options of the role, site values in the
   form of `zulip_admin_email` (`fundament.edge.zulip.<option>`):
   - `zulip_enable_push_and_agree_to_terms` (bool, required, no default). `true` states the site's
     acceptance of the vendor's Terms of Service for the Mobile Push Notification Service in the name
     of `zulip_admin_email`, that the server is registered there with its public name and that
     address, and that more than ten users need a paid plan of the vendor. `false` installs without
     push and accepts nothing. Not stated, the run is refused before it changes anything, on every
     converge and in check mode, fresh host or installed: the option is required, which is this
     repository's mechanism for a value only the site can state (the host is a refused input and the
     pre-flight refuses the run), and the role's `meta/fundament.yml` adds to that refusal the one
     line that names the value in the form a site states it and links the terms
     (<https://zulip.com/policies/terms>, the one link the installer's prompt names). The stop is not
     only before the installer: the role holds the two service lines of `settings.py` on every
     converge, and would otherwise switch an installed server's push off, or leave it on, without a
     word of the site. The earlier option `zulip_push_notifications` is gone without an alias; a model
     that still states it does not load, because a host `params` key no role declares is a load
     problem.
   - `zulip_usage_statistics` (bool, default `false`). The vendor needs only the basic metadata for
     the service; the statistics are an extra the site may give. Stating nothing sends nothing and
     accepts nothing. `true` without `zulip_enable_push_and_agree_to_terms: true` is refused by the
     role's first tasks, before any change (the model has no check between two parameters of a role,
     so the role's guard is where this repository refuses such a pair).
2. The installer's arguments follow the values: push true passes `--push-notifications
   --agree-to-terms-of-service`, false passes `--no-push-notifications`; statistics false passes
   `--no-submit-usage-statistics` (the installer takes it with either push flag).
3. The two service settings are held on every converge, not at install only: the role replaces the one
   assignment each of `ZULIP_SERVICE_PUSH_NOTIFICATIONS` and
   `ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS` in `/etc/zulip/settings.py` in place (the installer's own
   line, or the template's commented one; appended only where there is none), so the file never holds
   two that disagree, and restarts Zulip through the role's handler. Where push is true and the
   server is not registered for this name and address, the role runs `manage.py register_server
   --agree-to-terms-of-service` once and then writes `/var/lib/fundament-zulip-push-registration`
   (`registered <name> <address>`). That file is the whole answer to "registered": the vendor is never
   asked on a run, a changed name or address registers again (the registration is documented to
   update), and a rebuilt or restored host registers once. On a first install the installer registers
   too and the role then registers once more, loudly, where the installer would only have warned.
4. Product constant, no word: where push is true the role sets `require_e2ee_push_notifications` on
   every organisation of the server (`do_set_realm_property`). Cost: a person on an app older than
   12.0 gets no push notifications, instead of content in clear through the vendor. The role never
   sets it back.
5. The role never runs `register_server --deactivate`: it cannot be undone without the vendor's
   support. A server installed with the registration whose site now states `false` gets both
   settings off at its next converge (the server stops forwarding and uploading) and one line saying
   that the registration made earlier stays at the vendor and that deactivating it is the operator's
   hand step, which the role's README names. The repin note says: every site with a chat server
   states the value before it converges on this release.
6. `zulip_admin_email` stays a site value of its own. (Binding it from the site's `contact` is a
   separate question and not taken up here.)

### What a site loses without push

Push notifications to the official Zulip iOS and Android apps. The mobile apps still work while open.
Nothing else in 12.1's computed settings depends on the registration (`services` holds only
`mobile_push`, `submit_usage_statistics` and `security_alerts`; the last is a separate setting, off
by default). Missed-message mail is a separate matter (outgoing mail is not decided here).

### What the vendor receives where a site states it

As in the Context: at registration the hostname, the contact address and the server's generated
credential; every hour the basic metadata of each organisation and the audit rows named there, and
with `zulip_usage_statistics` the usage statistics; per notification ciphertext, timing, size and
priority and the device tokens. The basic metadata cannot be turned off while the registration is
used.

### What stays at the vendor, and with the site

After a deactivation the 12.1 documentation says the device tokens are kept only while a device's
registration is active; it states no deletion for the registration record, the uploaded metadata,
statistics and audit rows. Asking the vendor to delete them is a request under its privacy policy,
the operator's. `zulip_org_id` and `zulip_org_key` stay in `/etc/zulip/zulip-secrets.conf` and in every
dump of the backup.

## Consequences

- A new chat server and a rebuilt one are refused until its site states the value, and register
  nowhere unless it states `true`. A site that wants mobile notifications gains one line in its host's
  `params` and a decision it never took explicitly before (the terms, and the price above ten users);
  a site that does not want them states `false`.
- An existing server converges on this release only where its site states the value; one that states
  `true` keeps push, one that states `false` loses it (the repin note).
- The role's inputs grow by two booleans, the registration marker is the only new state on the host,
  and `meta/fundament.yml` gains the key `unstated`, the line a refused required option adds to its
  refusal.
- A test or trial must never reach the vendor's push service: the trial host's README now says a name
  that registers, accepts terms or takes telemetry is never allowed from a trial.

### What was shown on a machine

Ubuntu 26.04 machine of the trial tool, a site copy whose chat host stated no value, then the value
this decision names. The trial's proxy had the vendor's push name closed (no entry in either allow
list); no `register_server` was run on it in any form.

Of the form this decision replaces (two values, silent default off), at the commit before this change:

- **A server installed by the old role, push and statistics on, one converge** (record
  `20261222T002140Z-c1a5`, ok 364, changed 6, failed 0): both settings go from `True` to `False`
  (the two lines of `/etc/zulip/settings.py` are the only assignments of each, `grep -c` 2), the
  one-line report of the registration made earlier is printed, Zulip restarts (`zulip-django` up),
  and no organisation has the end-to-end requirement set. A second converge (`20261222T003819Z-7af1`,
  ok 362, changed 1, failed 0) reports nothing changed for this role.
- **The hour mark.** After that converge the server's `update_analytics_counts` ran at 01:05:03
  UTC (`/var/log/zulip/analytics.log`) and `vm/proxy.log` holds no connection to the push name after
  the converge started.
- **A first install from a fresh machine, nothing stated** (record `20261222T014327Z-ddaa`, ok 388,
  changed 89, failed 0): the installer ran with `--no-push-notifications
  --no-submit-usage-statistics`, its log has no `register_server` and writes both lines as `False`,
  and no registration file exists. The installer's flags did not change with this decision.

Of this decision's form, on the snapshot of a server installed by the current role (both lines
`False`), with the installed product of this change:

- **Not stated, a converge** (record `20261222T121507Z-dd9b`): refused by the pre-flight, nothing
  ran on the host (`failures=1`, `changed=0`, `ok=0`). The line, verbatim: `host chat:
  fundament.edge.zulip.zulip_enable_push_and_agree_to_terms is required and no level sets it: state
  true to accept the Zulip Terms of Service (https://zulip.com/policies/terms) and register the
  server for mobile push notifications, or false to install without push and accept nothing; the
  converge changes nothing on this host until the site says which (decision 51: the host has a
  refused input)`. After it the checksum and modification time of `/etc/zulip/settings.py`, the
  Zulip service's start time and the files under `/var/lib/fundament-zulip*` were as before.
- **Not stated, check mode** (record `20261222T121523Z-d595`): the same refusal, `changed=0`,
  `ok=0`.
- **`false` stated** (record `20261222T121554Z-54fc`, ok 369, changed 3, failed 0): none of the
  three changes is of this role (package lists, an SSSD report, the backup role's host key pin); the
  role's 42 tasks changed nothing, and the settings file and the service were as before.
- **`true` stated, check mode only** (record `20261222T123238Z-1b6b`, changed 6, failed 0): the
  diff shows the push line going to `True`, the role says that the real run registers the server once,
  and the `register_server`, record and installer tasks are skipped. `vm/proxy.log` has no new line
  during the run (3511 lines before and after, none for the push name in the hours of the runs).
- **The installer's argument list**, rendered with the role's own expression: true and statistics
  false `--push-notifications --agree-to-terms-of-service --no-submit-usage-statistics`; true and
  true `--push-notifications --agree-to-terms-of-service`; false and false `--no-push-notifications
  --no-submit-usage-statistics`.
- **An old name in a model**: a host `params` key of `zulip_push_notifications` is a load problem
  (`role fundament.edge.zulip declares no option zulip_push_notifications`), shown on a copy of the
  example fixture site.

### Not shown, and not verified

- Nothing with push true ran for real: not the registration, not the single `register_server` run,
  not the organisations' end-to-end setting, not statistics true. A fresh install with this decision's
  values was not run either (the installer's flags are those of the earlier form, shown there). They
  are first shown on a real site by its operator. What was shown for that path: a dry run with the value true changes nothing on the host
  and contacts nobody (the `register_server` task is skipped by Ansible's check mode, and the task
  before it says what the real run does), and the rendered installer arguments.
- The vendor's terms page was read only in part (the fetch cut it at about 40,000 of 54,000
  characters); governing law, indemnity and the liability cap come from a summary. The data processing
  addendum and the Rules of Use were not read. The pages show an effective date of 2026-12-31, so the
  terms in force may differ.
- What the vendor deletes after `--deactivate`; what happens to an organisation over ten users
  without a plan (the client sets `push_notifications_enabled` false where the vendor refuses,
  `zerver/lib/push_notifications.py:1555-1564`; no vendor statement); that desktop and web
  notifications do not depend on the push service (from memory, not read in 12.1).
- Nothing of 12.1's push flow was observed; it is read from the source and the bundled documents.

## Corrections

- 2026-12-22: the decision above is the first case of a rule that holds for every place that accepts a vendor's terms or registers a site with a vendor ([a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both](a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both.md)); its second case is the ACME issuer. Nothing of the decision changes.
