# fundament (roles/psu_exporter). Sourced, never executed.
#
# Power supplies the BMC cannot see. The FSP TwinsPro cages in the standard
# W880 chassis have no management lead to the board, so their PMBus modules
# are read over a CP2112 USB-to-SMBus bridge instead. Rows come out in the
# same `index|present|ac_ok|failure|volts|watts|temp|fan` shape. Values
# are decoded here rather than by the collector, so the two libraries hand
# over the same units and neither caller has to know the wire format.
#
# Word reads only. The kernel pmbus driver is deliberately unused: probing it
# reads block registers that the FSP answers with a bogus length, which panics
# the SMBus layer. doc/admin/reference/hardware/asrock-w880d4id-2q.md,
# "The four registers read over the bridge".

# The bus number moves with graphics enumeration on every boot; the adapter
# name does not.
PSU_PMBUS_ADAPTER="${PSU_PMBUS_ADAPTER:-CP2112}"
PSU_PMBUS_ADDRS="${PSU_PMBUS_ADDRS:-0x58 0x59}"
# One caller is upsmon deciding whether to halt, so a wedged bus has to read
# as "cannot tell" rather than block.
PSU_PMBUS_TIMEOUT="${PSU_PMBUS_TIMEOUT:-10}"

# STATUS_INPUT bit 4 (VIN undervoltage fault) and bit 3 (unit off for low
# input). Measured on a cord pull: both assert, neither does on a live feed.
PSU_PMBUS_ACLOST_MASK="${PSU_PMBUS_ACLOST_MASK:-0x18}"
# STATUS_WORD bits that mean the supply itself is broken: VOUT, IOUT/POUT,
# FANS, temperature, CML. Pointedly not the INPUT, POWER_GOOD and OFF bits -
# a pulled cord sets all three, and that is PsuRedundancyLost, not PsuFailure.
PSU_PMBUS_FAILURE_MASK="${PSU_PMBUS_FAILURE_MASK:-0xc436}"

PSU_PMBUS_REG_VIN=0x88
PSU_PMBUS_REG_PIN=0x97
PSU_PMBUS_REG_STATUS_INPUT=0x7c
PSU_PMBUS_REG_STATUS_WORD=0x79
PSU_PMBUS_REG_TEMP=0x8d
PSU_PMBUS_REG_FAN=0x90

# Echoes the bus number of the bridge, or fails when no bridge is fitted.
psu_pmbus_bus() {
    for _name in /sys/bus/i2c/devices/i2c-*/name; do
        [ -r "$_name" ] || continue
        case "$(cat "$_name" 2>/dev/null)" in
            *"$PSU_PMBUS_ADAPTER"*)
                _dir=${_name%/name}
                echo "${_dir##*/i2c-}"
                return 0
                ;;
        esac
    done
    return 1
}

_psu_pmbus_get() {
    if command -v timeout >/dev/null 2>&1; then
        timeout "$PSU_PMBUS_TIMEOUT" i2cget -y "$1" "$2" "$3" "$4" 2>/dev/null
    else
        i2cget -y "$1" "$2" "$3" "$4" 2>/dev/null
    fi
}

# PMBus LINEAR11: a signed 5-bit exponent over a signed 11-bit mantissa. The
# integer half is shell arithmetic; awk only applies the exponent, because the
# result is the one thing here that is not an integer.
_psu_lin11() {
    _v=$(( $1 ))
    _e=$(( _v >> 11 ))
    [ "$_e" -gt 15 ] && _e=$(( _e - 32 ))
    _m=$(( _v & 0x7ff ))
    [ "$_m" -gt 1023 ] && _m=$(( _m - 2048 ))
    awk -v m="$_m" -v e="$_e" 'BEGIN { printf "%.3f", m * 2 ^ e }'
}

# 0 = read, 1 = no bridge on this host, 2 = i2c-tools missing.
psu_pmbus_lines() {
    command -v i2cget >/dev/null 2>&1 || return 2
    _bus=$(psu_pmbus_bus) || return 1

    _idx=0
    for _addr in $PSU_PMBUS_ADDRS; do
        _idx=$((_idx + 1))
        _vin=$(_psu_pmbus_get "$_bus" "$_addr" "$PSU_PMBUS_REG_VIN" w)
        _pin=$(_psu_pmbus_get "$_bus" "$_addr" "$PSU_PMBUS_REG_PIN" w)
        _sin=$(_psu_pmbus_get "$_bus" "$_addr" "$PSU_PMBUS_REG_STATUS_INPUT" b)
        _sw=$(_psu_pmbus_get "$_bus" "$_addr" "$PSU_PMBUS_REG_STATUS_WORD" w)
        _temp=$(_psu_pmbus_get "$_bus" "$_addr" "$PSU_PMBUS_REG_TEMP" w)
        _fan=$(_psu_pmbus_get "$_bus" "$_addr" "$PSU_PMBUS_REG_FAN" w)

        # A module that will not answer is not there. Presence is the only
        # thing the bus can tell us about it, and psu_ac_state turns an absent
        # supply into `unknown` rather than a verdict.
        if [ -z "$_vin" ] || [ -z "$_sin" ] || [ -z "$_sw" ]; then
            printf '%d|0||||||\n' "$_idx"
            continue
        fi

        # The LINEAR11 mantissa alone decides zero - no exponent can make a
        # zero mantissa into a voltage, so this needs no float arithmetic.
        if [ $(( _sin & PSU_PMBUS_ACLOST_MASK )) -ne 0 ] || [ $(( _vin & 0x7ff )) -eq 0 ]; then
            _ac=0
        else
            _ac=1
        fi

        if [ $(( _sw & PSU_PMBUS_FAILURE_MASK )) -ne 0 ]; then
            _fail=1
        else
            _fail=0
        fi

        printf '%d|1|%d|%d|%s|%s|%s|%s\n' "$_idx" "$_ac" "$_fail" \
            "$(_psu_lin11 "$_vin")" "${_pin:+$(_psu_lin11 "$_pin")}" \
            "${_temp:+$(_psu_lin11 "$_temp")}" "${_fan:+$(_psu_lin11 "$_fan")}"
    done
    return 0
}
