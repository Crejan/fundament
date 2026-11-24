# approval_broker

The approval broker `page` on the provider of the site's `approval-broker` service, in the order
of the tools' install document: refusals, `sudo` (for `become_user`), the release (through `fundament.linux.release_archive`: a
controller path or https url, sha256 checked on the host, unpacked under
`/usr/local/lib/releases/<archive>`, shared with `player` on one host; `bin/page` and the unit
copied by content), the account `page-svc`, `/etc/page`, the state directory once, the settings
(`"log": "stderr"`), `site.json`, `directory.json`, the approvals CA's public half, the broker's
key and certificate, the persons' certificates, the drop-in, `page init` once. One handler
chain: `page check` as `page-svc`, restart, `page status` until it answers, exit 0 with the
directory loaded.

Inputs: all bound by `bind_approval_broker` (release, listeners, TLS paths, limits, the two
files, the public halves, the key's slot, the certificates); mechanism defaults for the clock
slack, certificate days and the readiness wait.

Traps: the release is built from the tools' commit the site pins, `ccc563d` or later (the name
rule both sides enforce); `BUILD-INFO` and `page --version` ("built from <commit>") show it, but
the role decides by the sha256 alone, so the operator checks the commit once when building and
stating the release. The three TLS files are the operator's, made by hand; the role only asserts them, and a
replaced pair needs `systemctl restart page.service` by hand. Two steps on a fresh guest: the
first converge makes `page-svc` and stops at the TLS assert, naming the paths and what it found;
place them (key owned by `page-svc`, 0600; a root-owned key is refused, the account cannot read
it), then converge again. Order of all runs: `doc/model/approvals.md#two-converges`. The run refuses outside a
converge (no `as_of`) and on a host whose clock is behind the pinned site commit. The state
directory is never touched once made. The broker runs `/usr/bin/ssh-keygen` by that path, never
from PATH: the role installs `openssh-client` and refuses the host unless that file is executable;
without it the broker starts and vouches for nothing (`page status`: ssh-keygen-unusable, exit 7). A dry run on a fresh host writes nothing under `/etc/page`.
