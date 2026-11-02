# House style

- **Language.** English, ASCII hyphens, terse.
- **Comments** say why, never what. Reasoning about a change goes into the commit message.
- **Python over shell.** A program longer than a pipeline is Python. No `$(...)` inside
  quoted strings handed to other tools.
- **No inline content.** A file is a file under `files/` or `templates/`, not `content: |`.
- **Every program is a package**: an entry point, no `sys.path` insertion, no flat module
  loaded by path. The one exception is `tools/`, stdlib-only, run before any environment
  exists.
- **Dependencies.** Established tools over own code for genuinely hard work (keys,
  protocols, parsers); small own code stays where a library would add weight. Host-side
  programs are stdlib plus the host core library.
- **Idempotent, visible.** A state change on a host is idempotent and reports `changed`
  truthfully. A silent failure is a defect; a check that cannot run says so.
- **Migration is deletion.** A change that replaces something deletes it: no compatibility
  layer, no flag for old behaviour.
- **Nothing generated is tracked.** It is built by a target every consumer runs first.
- **Versions.** One version per package, read through `importlib.metadata`, 0.x and not
  bumped per change until the first release.
