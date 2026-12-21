# app_updates

A weekly timer that updates VS Code and rustup's stable toolchain where present (not uv: the host kit pins it and puts it back at every
converge); one tool failing does not skip the others. Writes `app_updates_last_run_timestamp_seconds` and
`app_updates_tool_success{tool}` to the textfile directory.

Inputs: `app_updates_enabled` (class or host), `app_updates_schedule`,
`app_updates_randomized_delay`; bound `app_updates_textfile_dir`.

Traps: no full `apt upgrade`, by design: pinned drivers stay pinned. false stops installing
but does not remove a timer already there.
