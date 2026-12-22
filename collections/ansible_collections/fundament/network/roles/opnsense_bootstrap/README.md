# opnsense_bootstrap

Unattended OPNsense from a FreeBSD cloud image: places `/conf/config.xml`, runs opnsense-bootstrap
and checks the box that comes back. Runs in `playbooks/opnsense_build.yml`, never in a converge.

Inputs: bound from the appliance host's interfaces, attachments and slots (see the argument spec);
per host the firmware type, mirror (an https URL, checked at load) and convert switch, and
`opnsense_bootstrap_dns_servers`; `opnsense_bootstrap_url` and `opnsense_bootstrap_sha256` for a script
other than the pinned one.

Traps: the script is run as root and replaces the base system, so it is fetched against a sha256 that
the box checks (`sha256 -q` on the appliance) before it runs: the role pins the vendor's tag of its default
release (`vars/main.yml`), a mismatch removes the file and stops the play, and a site's own
`opnsense_bootstrap_url` states its digest as `opnsense_bootstrap_sha256`; without one the script is fetched unchecked, the run
prints a warning line and `fundament check` lists a finding. The
vendor states no digest and its tags are unsigned, so the pin is first-use trust. The image has no Python and discovery hangs instead of failing, so everything before the
reboot is `raw` and the interpreter is pinned. A box that is OPNsense without a config stops the
run, never a re-seed. A seed's `<gateways>` item that fails validation is deleted by a migration to
syslog only, so the default route is checked afterwards. A subscription in the seed makes the
package set disagree with the repository until the conversion, hence `business.yml` runs apart;
`firmware update` detaches and reboots by itself, so nothing may follow it.
