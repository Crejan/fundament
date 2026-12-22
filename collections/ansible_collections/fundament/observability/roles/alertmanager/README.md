# alertmanager

Alert routing, inhibits, receivers and the chat and issue bridges.

Inputs: `meta/argument_specs.yml`. Bound from the model: `alertmanager_ui_url`, `alertmanager_kit_prefix`, `alertmanager_smtp_smarthost`, `alertmanager_smtp_tls`, `alertmanager_smtp_user`, `alertmanager_smtp_password`, `alertmanager_smtp_from`, `alertmanager_email_to`, `alertmanager_user_emails`, `alertmanager_github_repo`, `alertmanager_github_token`, `alertmanager_zulip_stream`, `alertmanager_zulip_subscribers`, `alertmanager_zulip_rc_ref`.

Traps:

- The group key has no instance: one outage over ten hosts is one thread.
- The digest route matches with continue, so a catch-all child replaces the root's receiver.
- The watchdog is the only proof of the chat path; its receiver never resolves.
- A restart succeeds on a rejected config: the handler polls /-/healthy.
- No receiver declared is silence, not a failed converge.
- Mail goes through the site's one `smtp-relay` provider (`doc/model/observability.md`). With a login the
  password is read from `/etc/alertmanager/smtp-password` (mode 0400, alertmanager), never from the
  configuration; the login goes only over TLS, so `smtp_require_tls` follows the row (true for
  starttls). Alertmanager takes port 465 for implicit TLS and every other port for plain TCP
  then STARTTLS, so the model refuses implicit TLS on another port and STARTTLS on 465 where this
  role sends mail (a site whose only sender is the chat server is not held to it). The EHLO name is
  the host's own name (`smtp_hello`); the program's default, `localhost`, is what a relay may refuse.
