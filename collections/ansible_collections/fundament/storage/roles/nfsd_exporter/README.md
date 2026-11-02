# nfsd_exporter

Publishes `/proc/fs/nfsd/clients/*/{info,states}` and `pool_stats` through the textfile
collector, in the slow tier of observability's collector runner, which it asserts.

Inputs: bound `nfsd_exporter_textfile_dir`.

Traps: families contiguous and the file 0644, or node_exporter drops it whole. The address
carries a churning port (labels use the bare address). The file goes when nfsd is not loaded, so
alerts see absence. Never `echo expire` into a client's `ctl` while its callback is down.
