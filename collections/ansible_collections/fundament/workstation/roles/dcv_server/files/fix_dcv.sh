#!/bin/bash
set -euo pipefail

systemctl stop dcvserver

if [[ "${1:-}" == "-f" ]]; then
    systemctl stop gdm3
    rm -f /tmp/.X11-unix/X*
    sleep 2
    sudo systemctl isolate multi-user.target
    sudo systemctl isolate graphical.target
fi

systemctl start dcvserver
