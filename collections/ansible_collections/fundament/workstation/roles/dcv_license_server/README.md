# dcv_license_server

Reprise RLM for NICE DCV, on a container or a VM, under its own account and unit.

Inputs: bound `dcv_license_server_license`, `_isv_settings` (slots of the service), `_port`;
`_user`, `_log`, `_bundle_url`, `_bundle_sha256`.

Traps: the host id is the NIC's MAC, which must be the one the license is signed against: a daemon
on another MAC starts and refuses every checkout, so write the MAC on the host's port. The RLM and
ISV ports of the license file must equal the service's endpoints. The bundle is extracted only
when the binary is absent. A license change reloads in place, no restart.
