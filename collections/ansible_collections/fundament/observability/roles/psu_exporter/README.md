# psu_exporter

Power-supply state in band, from the BMC or a PMBus bridge.

Inputs: `meta/argument_specs.yml`. Bound from the model: `psu_exporter_textfile_dir`.

Traps:

- Nothing to report is not a failure: only a failed query sets psu_collector_success to 0.
- The transport is discovered, never declared.
- psu_ac_ok, psu_present, psu_collector_success and psu_collector_last_run_seconds are read by nut's halt decision.
- A cord pull is no supply failure: the PMBus mask excludes the input bits.
