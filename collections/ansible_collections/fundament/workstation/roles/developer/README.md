# developer

The toolchain every machine people build on carries: build packages, VS Code, rustup. Input:
`developer_packages`. Git is set for NFS working trees (no fsmonitor, inotify cannot see another
client's writes).

Traps: uv is the host kit's pinned one at `host_kit_uv_bin` (`/usr/local/bin/uv` by default; the
role installs none). rustup is bootstrapped once, where `/usr/local/cargo/bin/rustup` is absent, from
the vendor's released `rustup-init`, pinned by version and sha256 per target triple (constants in
`vars/main.yml`): a file with another digest is refused before anything runs. The stable toolchain
is then fetched by rustup from the vendor's channel and kept current by `app_updates`, which is
trust in the vendor's https channel and not a pin. The host needs egress to `static.rust-lang.org`
for both. The stable toolchain's `creates` names x86_64: on another architecture the task runs
every time, harmlessly.

The VS Code repository's key is refused unless its text has the sha256 the role pins
(`developer_vscode_key_sha256`). A rotated key stops the run with both hashes: the pin is updated
after the new fingerprint is compared with the vendor's page, never by switching the check off.
