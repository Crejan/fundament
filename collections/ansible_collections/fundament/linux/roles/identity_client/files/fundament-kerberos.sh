# fundament identity_client: speak up only when an interactive login has no valid
# Kerberos ticket; silent otherwise.
if [ -n "$PS1" ] && command -v klist >/dev/null 2>&1; then
    if ! klist -s 2>/dev/null; then
        printf 'Kerberos: no valid ticket; run kinit to get one\n'
    fi
fi
