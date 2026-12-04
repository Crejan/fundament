# realtime_limits

RT throttling off and `perf` without root (`/etc/sysctl.d/99-realtime.conf`); removes the
limits file for every login an earlier release wrote. No inputs. The resource limits are the
entitlement `realtime-use`'s, written for its group by `fundament.linux.group_limits`. Traps: the
sysctl applies at once, for every process on the host.
