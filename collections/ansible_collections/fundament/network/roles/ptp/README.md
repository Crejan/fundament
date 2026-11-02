# ptp

PTP (IEEE 1588) with linuxptp: agreement between hosts, not better absolute time. A serving
host is a grandmaster on the shared segment, others are clients; a host with cameras is a master
on those ports too.

Inputs: `ptp_shared_role` and `ptp_shared_port` (a class sets client, the serving host's own row
master), `ptp_ports` (port -> role, time_stamping), `ptp_domain`, the priorities,
`ptp_utc_offset`, `ptp_step_threshold`.

Traps: chrony owns `CLOCK_REALTIME`; phc2sys runs system to PHC, never the reverse, and a client
port needs a PHC or ptp4l becomes a second writer. A PHC runs the PTP scale, leading UTC by
`ptp_utc_offset`: a camera stamp is not wall clock. A running instance proves nothing, the servo
state in its journal does (`s2`, offset in ns). A step threshold of the tools' `0.0` steps at start
only, and a servo that loses lock never returns. A port without a link gets no entry: some drivers'
PHC has no valid tick rate there. `pmc` needs `-s /var/run/ptp4l-<port>`. UDP 319 and 320 must be open.
