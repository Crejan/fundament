#!/bin/bash
# /usr/local/lib/fundament/seat-lib.sh
#
# Shared seat-helper primitives, sourced by the privileged helpers in
# /usr/local/sbin (_fundament-claim-seat-helper, _fundament-release-seat-helper,
# _fundament-server-claim-helper, _fundament-server-release-helper). Not executable and
# not a service: pure bash functions, no runtime dependency beyond what the
# helpers already need (jq, awk, systemd).
#
# Callers are expected to run under `set -euo pipefail`.

# The seat's display manager, by its unit's name: seat.conf sets lightdm from Ubuntu 26.04; the
# default is what every seat before it has.
FUNDAMENT_DISPLAY_MANAGER=${FUNDAMENT_DISPLAY_MANAGER:-gdm3}
FUNDAMENT_GDM_CONF=${FUNDAMENT_GDM_CONF:-/etc/gdm3/custom.conf}
# LightDM reads this drop-in after the packaged ones and before lightdm.conf, which sets no autologin.
FUNDAMENT_LIGHTDM_AUTOLOGIN=${FUNDAMENT_LIGHTDM_AUTOLOGIN:-/etc/lightdm/lightdm.conf.d/60-fundament-autologin.conf}
FUNDAMENT_RES_FILE=${FUNDAMENT_RES_FILE:-/run/fundament/reservation.json}

# --- DCV ---------------------------------------------------------------------

# `dcv list-sessions` output, or empty when dcvserver is down/unreachable.
# Must never be fatal: unreachable means "unknown", not "claim denied".
fundament_dcv_sessions() { dcv list-sessions 2>/dev/null || true; }

# Owner of the first live DCV session, empty if none.
fundament_dcv_owner() {
    fundament_dcv_sessions | awk -F'owner:' '/owner:/ {split($2, a, " "); print a[1]; exit}'
}

# Start dcvserver if needed and wait up to $1 s (default 20) until it answers.
# Non-destructive: `start` is a no-op on a running server, unlike `restart`
# which drops live sessions.
fundament_ensure_dcvserver() {
    systemctl is-active --quiet dcvserver || systemctl start dcvserver >/dev/null 2>&1 || true
    local _i
    for _i in $(seq 1 "${1:-20}"); do
        dcv list-sessions >/dev/null 2>&1 && return 0
        sleep 1
    done
    return 1
}

# --- graphical sessions ------------------------------------------------------

# Login name of the first graphical session owned by a real user (uid >= 1000),
# empty if none. The greeter's own session (gdm or lightdm user) is skipped by the uid floor.
fundament_gfx_owner() {
    local sid type owner_uid
    while read -r sid; do
        [[ -z "$sid" ]] && continue
        type=$(loginctl show-session "$sid" -p Type --value 2>/dev/null || echo "")
        [[ "$type" == "x11" || "$type" == "wayland" ]] || continue
        owner_uid=$(loginctl show-session "$sid" -p User --value 2>/dev/null || echo "0")
        if (( owner_uid >= 1000 )); then
            loginctl show-session "$sid" -p Name --value 2>/dev/null || echo ""
            return 0
        fi
    done < <(loginctl list-sessions --no-legend 2>/dev/null | awk '{print $1}')
    echo ""
}

# True while any graphical session (greeter included) holds a seat.
fundament_any_gfx_session() {
    local sid type
    while read -r sid; do
        [[ -z "$sid" ]] && continue
        type=$(loginctl show-session "$sid" -p Type --value 2>/dev/null || echo "")
        [[ "$type" == "x11" || "$type" == "wayland" ]] && return 0
    done < <(loginctl list-sessions --no-legend 2>/dev/null | awk '{print $1}')
    return 1
}

fundament_wait_any_gfx() {
    local _i
    for _i in $(seq 1 "${1:-30}"); do
        fundament_any_gfx_session && return 0
        sleep 1
    done
    return 1
}

# --- display manager autologin -----------------------------------------------

fundament_autologin_enabled() {
    if [[ "$FUNDAMENT_DISPLAY_MANAGER" == lightdm ]]; then
        [[ -f "$FUNDAMENT_LIGHTDM_AUTOLOGIN" ]]
        return
    fi
    [[ -f "$FUNDAMENT_GDM_CONF" ]] || return 1
    grep -Eq '^[[:space:]]*AutomaticLoginEnable[[:space:]]*=[[:space:]]*true' "$FUNDAMENT_GDM_CONF"
}

# gdm: force AutomaticLoginEnable=false and drop any AutomaticLogin user; every other [daemon] key
# stays, no crudini dependency. lightdm: remove the drop-in. Idempotent.
fundament_disable_autologin() {
    if [[ "$FUNDAMENT_DISPLAY_MANAGER" == lightdm ]]; then
        rm -f "$FUNDAMENT_LIGHTDM_AUTOLOGIN"
        return 0
    fi
    [[ -f "$FUNDAMENT_GDM_CONF" ]] || return 0
    awk '
        BEGIN { in_daemon = 0; ale_seen = 0 }
        /^\[daemon\]/ { in_daemon = 1; print; next }
        /^\[/ {
            if (in_daemon && !ale_seen) print "AutomaticLoginEnable=false"
            in_daemon = 0; print; next
        }
        in_daemon && /^[[:space:]]*#?[[:space:]]*AutomaticLoginEnable[[:space:]]*=/ {
            print "AutomaticLoginEnable=false"; ale_seen = 1; next
        }
        in_daemon && /^[[:space:]]*#?[[:space:]]*AutomaticLogin[[:space:]]*=/ { next }
        { print }
        END {
            if (in_daemon && !ale_seen) print "AutomaticLoginEnable=false"
        }
    ' "$FUNDAMENT_GDM_CONF" > "${FUNDAMENT_GDM_CONF}.new"
    mv "${FUNDAMENT_GDM_CONF}.new" "$FUNDAMENT_GDM_CONF"
    chmod 644 "$FUNDAMENT_GDM_CONF"
}

# gdm: set AutomaticLogin in custom.conf (needs crudini). Wayland is switched off for older GDM;
# GDM 50 does not read the key.
fundament_gdm_autologin_conf() {
    local user="$1" current
    install -d -m0755 /etc/gdm3 || return 1
    crudini --set "$FUNDAMENT_GDM_CONF" daemon WaylandEnable false || return 1
    crudini --set "$FUNDAMENT_GDM_CONF" daemon AutomaticLoginEnable true || return 1
    current=$(crudini --get "$FUNDAMENT_GDM_CONF" daemon AutomaticLogin 2>/dev/null || true)
    [[ "$current" == "$user" ]] && return 0
    crudini --set "$FUNDAMENT_GDM_CONF" daemon AutomaticLogin "$user" || return 1
    return 2
}

# lightdm: the drop-in names the user, and the session where the claim gave one, else LightDM
# takes the user's own from AccountsService. Written whole; 2 when it changed.
fundament_lightdm_autologin_conf() {
    local user="$1" session="${2:-}" new
    new=$(printf '[Seat:*]\nautologin-user=%s\nautologin-user-timeout=0\n' "$user")
    [[ -z "$session" ]] || new+=$(printf '\nautologin-session=%s' "$session")
    if [[ -f "$FUNDAMENT_LIGHTDM_AUTOLOGIN" && "$(cat "$FUNDAMENT_LIGHTDM_AUTOLOGIN")" == "$new" ]]; then
        return 0
    fi
    install -d -m0755 "$(dirname "$FUNDAMENT_LIGHTDM_AUTOLOGIN")" || return 1
    printf '%s\n' "$new" > "${FUNDAMENT_LIGHTDM_AUTOLOGIN}.new" || return 1
    mv "${FUNDAMENT_LIGHTDM_AUTOLOGIN}.new" "$FUNDAMENT_LIGHTDM_AUTOLOGIN" || return 1
    return 2
}

# autologin: make :0 USER's desktop. The display manager restarts only when the autologin user
# (or session) changes or it is down, so claiming again does not kill a live desktop. SESSION is
# LightDM's autologin session; GDM takes the user's from AccountsService.
fundament_autologin_desktop() {
    local user="$1" session="${2:-}" restart=0 sid _i status=0
    # A caller tests the status, which switches `set -e` off in here.
    if [[ "$FUNDAMENT_DISPLAY_MANAGER" == lightdm ]]; then
        fundament_lightdm_autologin_conf "$user" "$session" || status=$?
    else
        fundament_gdm_autologin_conf "$user" || status=$?
    fi
    case "$status" in
        0) ;;
        2) restart=1 ;;
        *) return 1 ;;
    esac
    systemctl is-active --quiet "$FUNDAMENT_DISPLAY_MANAGER" || restart=1
    if [[ "$restart" == 1 ]]; then
        systemctl restart "$FUNDAMENT_DISPLAY_MANAGER" \
            || { echo "Error: could not restart $FUNDAMENT_DISPLAY_MANAGER" >&2; return 1; }
    fi
    # Autologin takes a moment.
    for _i in $(seq 1 45); do
        while read -r sid; do
            [[ -n "$sid" ]] || continue
            [[ "$(loginctl show-session "$sid" -p Name --value 2>/dev/null || true)" == "$user" ]] || continue
            case "$(loginctl show-session "$sid" -p Type --value 2>/dev/null || true)" in
                x11|wayland) return 0 ;;
            esac
        done < <(loginctl list-sessions --no-legend 2>/dev/null | awk '{print $1}')
        sleep 1
    done
    echo "Error: autologin desktop for $user did not come up on :0" >&2
    return 1
}

# --- reservation record ------------------------------------------------------

# Seat ownership NEVER expires: a reservation ends only on an explicit release
# (fundament-release-seat, or _fundament-server-release-helper for an operator override).
# The `expires` field is the CONNECT TOKEN's TTL and nothing else - an expired
# token is refused by the verifier, while the seat stays owned. The owner
# re-running fundament-claim-seat mints a fresh token without touching their session.

# Read the reservation record into FUNDAMENT_RES_USER (owner, empty when unheld) and
# FUNDAMENT_RES_EXP (token expiry, 0 when absent or unparseable). Always returns 0.
# shellcheck disable=SC2034  # FUNDAMENT_RES_* are out-params
fundament_read_reservation() {
    local res_file="${1:-$FUNDAMENT_RES_FILE}"
    FUNDAMENT_RES_USER=""
    FUNDAMENT_RES_EXP=0
    [[ -f "$res_file" ]] || return 0
    FUNDAMENT_RES_USER=$(jq -r '.user // empty' "$res_file" 2>/dev/null || echo "")
    FUNDAMENT_RES_EXP=$(jq  -r '.expires // 0'  "$res_file" 2>/dev/null || echo 0)
    [[ "$FUNDAMENT_RES_EXP" =~ ^[0-9]+$ ]] || FUNDAMENT_RES_EXP=0
    return 0
}
