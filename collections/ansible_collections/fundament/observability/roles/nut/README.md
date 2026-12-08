# nut

The UPS over SNMP, its textfile metrics and the dual-supply halt decision.

Inputs: `meta/argument_specs.yml`. Bound from the model: `nut_kit_prefix`, `nut_textfile_dir`, `nut_snmp_host`, `nut_snmp_sec_name`, `nut_snmp_auth_password`, `nut_snmp_priv_password`, `nut_halt_command`, `nut_mains_psu`.

Traps:

- One trigger, one context: the timer runs the decider as root; upsmon is masked.
- OB LB is a candidate: the decider halts only once the mains-fed supply lost AC too.
- nut_halt_command is the arm switch: empty logs and stays up.
- The hook that powers the UPS off is diverted: this host is not the UPS's only load.
- A wrong SNMPv3 identity fails the driver, not the play.
- The converge compares node_exporter's live fast timer with nut_psu_collector_seconds: change both.
