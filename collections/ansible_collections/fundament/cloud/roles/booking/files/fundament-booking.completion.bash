# Bash completion for fundament-booking. Typer answers the actual completions: the
# function re-invokes the CLI with _FUNDAMENT_BOOKING_COMPLETE set (the protocol and
# this script's shape come from typer's own COMPLETION_SCRIPT_BASH template).
_fundament_booking_completion() {
    local IFS=$'\n'
    COMPREPLY=( $( env COMP_WORDS="${COMP_WORDS[*]}" \
                   COMP_CWORD=$COMP_CWORD \
                   _FUNDAMENT_BOOKING_COMPLETE=complete_bash $1 ) )
    return 0
}

complete -o default -F _fundament_booking_completion fundament-booking
