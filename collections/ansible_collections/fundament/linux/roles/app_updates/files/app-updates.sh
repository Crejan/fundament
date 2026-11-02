#!/bin/bash
# Weekly out-of-band update of unpinned developer software.
# Updates ONLY three tools, each only if present on the host:
#   1. VS Code  (apt package `code` from the Microsoft repo, targeted upgrade)
#   2. uv       (astral.sh installer -> `uv self update`)
#   3. rustup   (system-wide toolchain -> `rustup update stable`)
# Nothing pinned is touched: no full `apt upgrade`, no driver/DCV/exporter bumps.
# set -u but NOT set -e: one tool failing must not skip the others. Each block
# handles its own errors and records a per-tool status for the summary metric.
set -u

TEXTFILE_DIR="${APP_UPDATES_TEXTFILE_DIR:?}"

# Per-tool result: 1 = success (or up to date), 0 = failure, absent = skipped.
declare -A RESULT

log() { echo "[app-updates] $*"; }

# --- 1. VS Code -------------------------------------------------------------
update_code() {
  if ! dpkg -s code >/dev/null 2>&1; then
    log "code: not installed, skipping"
    return
  fi
  local old new
  old=$(dpkg-query -W -f='${Version}' code 2>/dev/null)
  log "code: current version ${old}"
  if ! DEBIAN_FRONTEND=noninteractive apt-get update >/dev/null 2>&1; then
    log "code: apt-get update failed"
    RESULT[code]=0
    return
  fi
  if DEBIAN_FRONTEND=noninteractive apt-get install --only-upgrade -y code; then
    new=$(dpkg-query -W -f='${Version}' code 2>/dev/null)
    if [ "$old" = "$new" ]; then
      log "code: already up to date (${new})"
    else
      log "code: updated ${old} -> ${new}"
    fi
    RESULT[code]=1
  else
    log "code: apt upgrade failed"
    RESULT[code]=0
  fi
}

# --- 2. uv ------------------------------------------------------------------
update_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    log "uv: not installed, skipping"
    return
  fi
  local old new
  old=$(uv --version 2>/dev/null)
  log "uv: current version ${old}"
  if uv self update; then
    new=$(uv --version 2>/dev/null)
    if [ "$old" = "$new" ]; then
      log "uv: already up to date (${new})"
    else
      log "uv: updated ${old} -> ${new}"
    fi
    RESULT[uv]=1
  else
    log "uv: self update failed"
    RESULT[uv]=0
  fi
}

# --- 3. rustup / stable toolchain ------------------------------------------
update_rustup() {
  local rustup_bin=/usr/local/bin/rustup
  export RUSTUP_HOME=/usr/local/rustup
  export CARGO_HOME=/usr/local/cargo
  if [ ! -x "$rustup_bin" ]; then
    log "rustup: not installed, skipping"
    return
  fi
  local old new
  old=$("$rustup_bin" run stable rustc --version 2>/dev/null)
  log "rustup: current stable ${old}"
  if "$rustup_bin" update stable; then
    new=$("$rustup_bin" run stable rustc --version 2>/dev/null)
    if [ "$old" = "$new" ]; then
      log "rustup: stable already up to date (${new})"
    else
      log "rustup: stable updated ${old} -> ${new}"
    fi
    RESULT[rustup]=1
  else
    log "rustup: update failed"
    RESULT[rustup]=0
  fi
}

update_code
update_uv
update_rustup

# --- Observability: node_exporter textfile metric ---------------------------
# Only if the collector directory exists (node_exporter present). Atomic write.
if [ -d "$TEXTFILE_DIR" ]; then
  OUTPUT="${TEXTFILE_DIR}/app_updates.prom"
  TMP=$(mktemp "${OUTPUT}.XXXXXX")
  now=$(date +%s)
  {
    echo '# HELP app_updates_last_run_timestamp_seconds Unix time of the last app-updates run.'
    echo '# TYPE app_updates_last_run_timestamp_seconds gauge'
    echo "app_updates_last_run_timestamp_seconds ${now}"
    echo '# HELP app_updates_tool_success Result of the last per-tool update (1=ok, 0=failed).'
    echo '# TYPE app_updates_tool_success gauge'
    for tool in code uv rustup; do
      if [ -n "${RESULT[$tool]:-}" ]; then
        echo "app_updates_tool_success{tool=\"${tool}\"} ${RESULT[$tool]}"
      fi
    done
  } > "$TMP" && chmod 0644 "$TMP" && mv "$TMP" "$OUTPUT" || rm -f "$TMP"
fi

log "run complete"
