# opnsense_bootstrap

Unattended OPNsense from a FreeBSD cloud image: places `/conf/config.xml`, runs opnsense-bootstrap
and checks the box that comes back. Runs in `playbooks/opnsense_build.yml`, never in a converge.

Inputs: bound from the appliance host's interfaces, attachments and slots (see the argument spec);
per host the firmware type, mirror and convert switch, and `opnsense_bootstrap_dns_servers`.

Traps: the image has no Python and discovery hangs instead of failing, so everything before the
reboot is `raw` and the interpreter is pinned. A box that is OPNsense without a config stops the
run, never a re-seed. A seed's `<gateways>` item that fails validation is deleted by a migration to
syslog only, so the default route is checked afterwards. A subscription in the seed makes the
package set disagree with the repository until the conversion, hence `business.yml` runs apart;
`firmware update` detaches and reboots by itself, so nothing may follow it.
