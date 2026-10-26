# House style

- **Language.** English everywhere. ASCII hyphens, no em-dashes, no
  Unicode punctuation. Terse: say it once, no padding, no restating.
- **Comments.** A comment says why, never what. A value carries one line
  at its definition saying why that value. Reasoning that belongs to a
  change goes into the commit message, not into the file. Delete a comment
  that restates the code.
- **Python over shell.** A program longer than a pipeline is Python. Shell
  stays for one-line glue. No `$(...)` command substitution inside quoted
  strings handed to other tools; prefer simple quoting.
- **No inline content.** Ansible `copy` with `content: |` and heredocs in
  tasks are not used; a file is a file under `files/` or a template under
  `templates/`.
- **Every program is a package.** No flat module loaded by path, no
  `sys.path` insertion, no hyphenated module file names. A console
  program is an entry point of a package; tests import the package. The
  one exception is `tools/`: stdlib-only scripts that make and the hooks
  run before any environment exists; they import nothing from each other
  and are tested as programs.
- **Dependencies.** A new external dependency is a maintenance obligation on
  every host that carries it; it is added for genuinely hard work (TLS,
  parsing, retry) with one line saying why, never to save twenty lines.
  Host-side programs are stdlib plus the host core library.
- **Idempotent, visible, logged.** Every state change on a host is
  idempotent, reports `changed` truthfully, and logs what it changed and
  why. A silent failure is a defect; a check that cannot run says so.
- **Migration is deletion.** When a unit replaces another, the old one is
  removed in the same change. No compatibility layer, no dual path.
- **No churning files.** Nothing generated is tracked. A generated file is
  built by a target every consumer runs first.
- **Versions.** Every package carries one version, read through
  `importlib.metadata`, never a second copy in code. A change in behaviour
  bumps it on the branch that makes the change.
