# realtime_tuning

The part of the source's realtime kernel role that is no kernel: IRQ and workqueue pinning to the
housekeeping CPUs, watchdogs on those CPUs, governor and frequency cap, PL1 through RAPL, irqbalance
off, low-latency ports, sudo for `cset`, `chrt`, `taskset`. Kernel and line: `fundament.linux.boot`.

Inputs: `realtime_tuning_isolated_cpus` (bound), `_port_glob`, `_ring_size`, `_max_freq`,
`_power_limit_w`.

Traps: housekeeping is every CPU the host has minus the isolated set, from `processor_vcpus`; before
the first reboot under `nosmt` that holds the sibling threads too, which pins nothing wrongly.
The sudo rule grants `cset`, `chrt` and `taskset` to every login, which is what a shared RT rig
wants and a reason this class is no general one.
