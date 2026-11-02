# fundament (roles/psu_exporter). Sourced, never executed.
#
# Normalises the host's own BMC into `index|present|ac_ok|failure|volts|watts|
# temp|fan`, one line per power supply - the same shape psu-pmbus.sh produces.
# The volts column is always empty: no BMC in the fleet measures input voltage
# in a form worth publishing.
#
# Reads the WHOLE sensor list in one call, because the power-supply sensor type
# holds only some of what the boards report - temperature, fan speed and input
# voltage carry their own types. Rows are then selected by NAME from the list
# below and anything unrecognised is ignored. That direction matters: an
# earlier version classified by exclusion, and the full table then fed it rows
# like VOLT_PSU1_VIN, whose permanent `ucr` would have marked a healthy supply
# absent.
#
# The fleet layouts are recorded per board: doc/admin/reference/hardware/
# supermicro-h12.md and asrock-w880d4id-2q.md, "Power supplies". Test any
# change to this file against all of them.

PSU_IPMI_DEV="${PSU_IPMI_DEV:-/dev/ipmi0}"
# An in-band read can wedge on a busy BMC, and one caller is upsmon deciding
# whether to halt. A timeout reads as "cannot tell", which is the safe answer.
PSU_IPMI_TIMEOUT="${PSU_IPMI_TIMEOUT:-15}"

# Rows are selected by exact name; the kind table is in the runbook. Two rules
# that must not be lost in an edit: presence is asserted by the status row
# SAYING so, never by its status column being `ok` - a board that cannot see
# its supplies answers `ok` with an empty reading - and an unrecognised row is
# ignored rather than guessed at.
PSU_IPMI_AWK='
BEGIN { FS = "|"; maxidx = 0 }
NF < 5 { next }
{
    name = $1; status = $3; state = $5
    gsub(/^[ \t]+|[ \t]+$/, "", name)
    gsub(/^[ \t]+|[ \t]+$/, "", status)
    gsub(/^[ \t\r]+|[ \t\r]+$/, "", state)
    ln = tolower(name); lst = tolower(status); ls = tolower(state)

    kind = ""
    if (ln ~ /^ps[0-9]+ status$/ || ln ~ /^sts_psu[0-9]+$/)      kind = "status"
    else if (ln ~ /^sts_psu[0-9]+_ac_lost$/)                     kind = "ac"
    else if (ln ~ /^sts_psu[0-9]+_(vout_ov|iout_oc)$/)           kind = "fault"
    else if (ln ~ /^pwr_psu[0-9]+_pin$/)                         kind = "watts"
    else if (ln ~ /^temp_psu[0-9]+$/)                            kind = "temp"
    else if (ln ~ /^psu[0-9]+_fan$/)                             kind = "fan"
    else                                                         next

    if (!match(ln, /psu?[0-9]+/)) next
    idx = substr(ln, RSTART, RLENGTH)
    gsub(/[^0-9]/, "", idx)
    idx = idx + 0
    if (idx <= 0) next

    # Analog rows: a value only counts when the sensor is actually reading.
    if (kind == "watts" || kind == "temp" || kind == "fan") {
        if (lst != "ok" || ls ~ /no reading/ || state == "") next
        if (kind == "watts") {
            watts[idx] = ls + 0
            if (ls + 0 <= 0) acbad[idx] = 1
        } else if (kind == "temp") {
            temp[idx] = ls + 0
        } else {
            fan[idx] = ls + 0
        }
        next
    }

    if (kind == "status") {
        seen[idx] = 1
        if (idx > maxidx) maxidx = idx
        if (ls ~ /presence detected|failure|ac lost|input lost/)  present[idx] = 1
        else                                                      present[idx] = 0
        if (ls ~ /ac lost|input lost|out-of-range|out of range/)   acbad[idx] = 1
        if (ls ~ /failure/)                                        fail[idx] = 1
        next
    }

    # Event-only row: not asserted unless it actually says something.
    if (lst == "ns" || state == "" || ls ~ /no reading|deassert|disabled/) next
    if (kind == "ac") { acbad[idx] = 1 } else { fail[idx] = 1 }
}
END {
    # A supply that will not report presence gets no feed or fault verdict:
    # empty publishes no series at all, where a 1 would vouch for a supply
    # nobody can see.
    for (i = 1; i <= maxidx; i++)
        if (i in seen)
            printf "%d|%d|%s|%s||%s|%s|%s\n", i, present[i],
                   (present[i] ? (acbad[i] ? 0 : 1) : ""),
                   (present[i] ? (fail[i] ? 1 : 0) : ""),
                   (i in watts ? watts[i] : ""),
                   (i in temp  ? temp[i]  : ""),
                   (i in fan   ? fan[i]   : "")
}'

_psu_ipmi_run() {
    if command -v timeout >/dev/null 2>&1; then
        timeout "$PSU_IPMI_TIMEOUT" ipmitool "$@" 2>/dev/null
    else
        ipmitool "$@" 2>/dev/null
    fi
}

# 0 = read, 1 = no BMC interface on this host, 2 = ipmitool missing or failed.
psu_ipmi_lines() {
    [ -c "$PSU_IPMI_DEV" ] || return 1
    command -v ipmitool >/dev/null 2>&1 || return 2

    _raw=$(_psu_ipmi_run sdr elist all) || return 2
    printf '%s\n' "$_raw" | awk "$PSU_IPMI_AWK"
    return 0
}

# Chassis input power in watts, from DCMI rather than from the power-supply
# sensors: it is the whole machine, not one supply, and it is the only power
# reading some boards have. Silent when the board does not implement it.
psu_ipmi_chassis_watts() {
    [ -c "$PSU_IPMI_DEV" ] || return 1
    command -v ipmitool >/dev/null 2>&1 || return 1

    _dcmi=$(_psu_ipmi_run dcmi power reading) || return 1
    _watts=$(printf '%s\n' "$_dcmi" \
        | sed -n 's/.*Instantaneous power reading:[[:space:]]*\([0-9][0-9]*\).*/\1/p' \
        | head -1)
    [ -n "$_watts" ] || return 1
    echo "$_watts"
}

# ok | lost | unknown, for one PSU index. Anything not positively read is
# `unknown`, including a supply that is not reporting presence - one that will
# not say it is there cannot vouch for its feed. The caller decides what
# unknown means.
psu_ac_state() {
    _want=$(printf '%s' "${1:-}" | tr -dc '0-9')
    [ -n "$_want" ] || { echo unknown; return 0; }

    _out=$(psu_ipmi_lines) || { echo unknown; return 0; }

    _verdict=unknown
    _oldifs=$IFS
    IFS='
'
    for _row in $_out; do
        IFS=$_oldifs
        if [ "${_row%%|*}" = "$_want" ]; then
            _rest=${_row#*|}
            _present=${_rest%%|*}
            _ac=${_rest#*|}
            _ac=${_ac%%|*}
            if [ "$_present" != 1 ]; then
                _verdict=unknown
            elif [ "$_ac" = 1 ]; then
                _verdict=ok
            else
                _verdict=lost
            fi
            break
        fi
        IFS='
'
    done
    IFS=$_oldifs
    echo "$_verdict"
}
