# developer

The toolchain every machine people build on carries: build packages, VS Code, uv, rustup. Input:
`developer_packages`. Git is set for NFS working trees (no fsmonitor, inotify cannot see another
client's writes).

Traps: uv and rustup come from the vendors' installers, downloaded and run once, unpinned, so the
host needs egress to them. The stable toolchain's `creates` names x86_64: on another architecture
the task runs every time, harmlessly.
