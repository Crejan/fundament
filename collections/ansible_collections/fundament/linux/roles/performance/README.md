# performance

The performance governor at boot (`cpu-performance.service`) and the perf tools of the
generic kernel. No input.

Traps: a realtime host gets its tools from its own kernel's package, so it does not run this
role. Masking the sleep targets is `base`'s on every machine, not this role's.
