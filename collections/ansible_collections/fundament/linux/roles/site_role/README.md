# site_role

Stages one site role on its host and runs it there with the host's own `ansible-core`, `-c local`;
the controller never loads it. With `site_role_target` the host is a play target's carrier: the
inner run reaches the target with `-c ssh`, the carrier key, the target's pinned host key lines and
no agent (`fundament play linux.site_roles`).

Inputs: `site_role_name`, `site_role_source`, `site_role_params` (from `converge.yml` or the
playbook), `site_role_stage`, `site_role_log`, `site_role_target` (empty: local).

Traps: the stage holds secrets, 0600 under a root 0700 directory, for one run; a killed run leaves it
until the next. `changed` comes from the recap line, never a search of the output. The inner run's
diffs and `debug` messages reach the controller, but for a role that takes a secret. On a play
target, pipelining fails where its sudo sets `requiretty`: its `login` says `requiretty: true`
and the run does not pipeline for it. More: `doc/linux.md#site_role`,
`doc/model/site-roles.md`.
