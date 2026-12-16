#!/bin/sh
# The trial host sits behind a high loopback port; the product dials the address it is given on
# port 22 and has no port option. Only a connection to the trial address is redirected.
for arg in "$@"; do
    case "$arg" in
        "$ADDRESS"|*@"$ADDRESS") exec /usr/bin/ssh -o HostName=127.0.0.1 -p "$PORT" "$@" ;;
    esac
done
exec /usr/bin/ssh "$@"
