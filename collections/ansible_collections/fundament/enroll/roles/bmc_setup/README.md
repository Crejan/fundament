# bmc_setup

First setup of a Redfish BMC from the controller, before the host has an OS: the login moves to
the host's administrator password, the BIOS gets its administrator password, its attributes and the
power restore policy. Run by `playbooks/bmc_setup.yml` (variable `host`); an action row, the
converge never runs it.

Inputs: bound `bmc_setup_address`, `bmc_setup_login` (slot `host/<host>/bmc-login`, record with
`user` and `password`), `bmc_setup_admin_password` (slot `host/<host>/bmc-admin-password`;
`shared_slots` points every host at one). Levels: the four `bmc_setup_attributes*` layers,
`bmc_setup_power_restore_policy`, `bmc_setup_admin_password_name`.

Traps: the login record is the operator's import and never rewritten: the administrator password is
tried first, the record's only while that fails. Not idempotent before the reboot: the Bios object
reports the old values, so a rerun stages them again and says changed. Every value is checked
against the registry before anything is written. Registry names are a vendor's dialect. The BIOS
administrator password cannot be read back; check mode cannot tell. A fresh BMC's first `Bios/SD`
PATCH carries `If-None-Match`, later ones `If-Match`.
