# alertmanager

Alert routing, inhibits, receivers and the chat and issue bridges.

Inputs: `meta/argument_specs.yml`. Bound from the model: `alertmanager_ui_url`, `alertmanager_kit_prefix`, `alertmanager_smtp_smarthost`, `alertmanager_smtp_from`, `alertmanager_email_to`, `alertmanager_user_emails`, `alertmanager_github_repo`, `alertmanager_github_token`, `alertmanager_zulip_stream`, `alertmanager_zulip_subscribers`, `alertmanager_zulip_rc_ref`.

Traps:

- The group key has no instance: one outage over ten hosts is one thread.
- The digest route matches with continue, so a catch-all child replaces the root's receiver.
- The watchdog is the only proof of the chat path; its receiver never resolves.
- A restart succeeds on a rejected config: the handler polls /-/healthy.
- No receiver declared is silence, not a failed converge.
