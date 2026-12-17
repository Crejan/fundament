# dcv_license_server

Reprise RLM for NICE DCV, on a container or a VM, under its own account and unit.

Inputs: bound `dcv_license_server_license`, `_isv_settings` (slots of the service), `_port`;
`_user`, `_log`, `_bundle_url`, `_bundle_sha256`.

Traps: the host id is the NIC's MAC, which must be the one the license is signed against, so write
the MAC on the host's port. The converge refuses first, before anything is installed, a license
whose HOST line names a MAC none of the host's NICs carries, and says both (a daemon on another MAC
starts and refuses every checkout). The MACs come from the converge's facts, also in check mode and
on a first run; a HOST line with another kind of id (ANY, ip=, host=) or none is not judged. The
RLM and ISV ports of the license file must equal the service's endpoints. The bundle is extracted only
when the binary is absent. A license change reloads in place, no restart.
