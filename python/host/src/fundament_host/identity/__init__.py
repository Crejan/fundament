"""The identity client's host programs: the login gate, the ticket sync with its user step
and session hook, and the FILE ccache reader they share. No module here imports TLS or
HTTP: the gate and the hook run inside sshd's PAM stack."""
