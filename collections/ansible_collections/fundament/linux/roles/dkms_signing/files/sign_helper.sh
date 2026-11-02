#!/bin/bash
SIGN_FILE=$(find /usr/src/linux-headers-$(uname -r)/scripts /usr/lib/linux-kbuild-*/scripts -name sign-file -executable 2>/dev/null | head -1)
[ -z "$SIGN_FILE" ] && { echo "sign-file not found" >&2; exit 1; }
"$SIGN_FILE" sha256 "$1" "$2" "$3"
