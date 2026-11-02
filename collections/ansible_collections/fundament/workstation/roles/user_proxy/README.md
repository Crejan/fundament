# user_proxy

Squid on the host, unit off, for a person whose device segment has no route out: they copy
`/etc/squid/user-proxy.conf.example` and run it in a terminal without root.

Inputs: `user_proxy_textfile_dir` (bound), `user_proxy_collector_dir`.

Traps: the collector reads listening sockets, never a file: a user's configuration may sit in a
home root cannot read. It emits 0 when nothing runs, so "none" differs from "never ran". The
collector runner is observability's.
