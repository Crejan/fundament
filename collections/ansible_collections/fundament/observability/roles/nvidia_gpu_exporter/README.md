# nvidia_gpu_exporter

The GPU exporter, a live scrape target.

Inputs: `meta/argument_specs.yml`. Bound from the model: `nvidia_gpu_exporter_port`.

Traps:

- The port lives once, in the service type; the binding hands it here.
