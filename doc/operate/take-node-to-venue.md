# Take a node to a venue

*Task.*

A travelling Proxmox node, with its guests, egresses at a venue through whatever is there: a cabled
LAN on its home port, a phone's USB tether, a venue's or a phone's Wi-Fi. The site's router VM on the
node stays the firewall between the guests and that uplink; the node itself admits nothing from it
([../network.md#roaming_uplink](../network.md#roaming_uplink)). Only the home port needs a value:
`away: true` before departure, removed after the return, one converge each. A tether, Wi-Fi or
another USB adapter needs none, and the Wi-Fi passphrase stays on the node.

## Files

- `hosts/<node>.yml`: `roaming_uplink: {wired: true, wireless: true}` once, `away: true` for a trip.
- `policy.lock`: unchanged; `fundament flows` shows no line.
- The site's own pages: the address the machine at the venue takes, and the record of the hand check.

## Before departure, after the return

| Step | Who | Command | Expect |
|---|---|---|---|
| Edit | agent | `away: true` in the block before departure, removed after the return | |
| Check | agent | `fundament check SITE`, `fundament flows --site SITE` | exit 0; no lock line changes |
| Dry run | operator | `fundament converge SITE --limit <node> --check --diff` | away: the home bridge `bridge-ports none`, the port's stanza gone, the port out of the wired `.network`'s `Name=!`; back home the reverse |
| Run | operator | the same without `--check` | `networkctl`: the home port `routable` on a DHCP LAN away, `unmanaged` and in its bridge back home |

The first converge with the block also writes the default route bridge's `post-up` line, the two
`.network` files, the fence table and its unit, and starts `fundament-uplink-fence.service`,
`systemd-networkd` and, with a radio, `iwd`.

## The machine at the venue

Where the site's router VM starts on boot from storage outside the locked pool, it serves the
management segment from boot on. Otherwise the machine the operator brings takes its management
address by hand on a port of the site's own switch (for example `ip addr add 192.0.2.250/26 dev
<port>`); the node answers on its own management address from boot on.

## At the venue

From that machine. On a controller `fundament ssh` holds the automation key and pins the node's host
key, and `-t` gives the prompts a terminal.

| Step | Command | Expect |
|---|---|---|
| Reach | `fundament ssh SITE <node> -t` | a root shell on the node |
| Unlock and start | `fundament-guests-up`, add `--vms` where the pool holds VMs | the passphrase prompt, then the guests up |
| Cable | the venue's cable into the home port | a lease within seconds: `networkctl` shows the port `routable` |
| Tether | the phone on USB, USB tethering on; an iPhone asks "Trust" once | the same |
| Wi-Fi | `iwctl device list`, then `iwctl station <radio> connect "<SSID>"` | the passphrase prompt, then the radio `routable` |
| Check | `ip route` | a default route through the uplink, metric 200 wired or 600 radio; the home route `linkdown` |

After the event, on the node: `iwctl known-networks "<SSID>" forget`.

Not covered: a captive portal (use the phone's tether), 802.1X on a port or a Wi-Fi network (an iwd
provisioning file by hand).

## Hand check

The bench simulation at home, recorded with property, date, product commit, environment and result.
On the node as root unless a step says otherwise.

| Property | Do | Expect |
|---|---|---|
| Home side unchanged | `ip route`; `networkctl`; `nft list table inet fundament_uplink`; `lldpcli show interfaces` | the default route via the home gateway, metric 0; no roaming link; the table present; only the home ports |
| Tether takes over | plug a phone with USB tethering on; then pull the home port | a lease and a default route at metric 200; then the home route `linkdown`, and from a guest `ping` and `curl` to the internet work |
| Away, the home port leases | `away: true` and converge; the home port on a spare switch with a second machine serving DHCP (dnsmasq) | the port in no bridge (`bridge link`), `routable` in `networkctl`, a default route at metric 200 |
| Nothing comes in | from that second machine `nc -vz <lease> 22` and `8006`; a route to a site prefix via the lease, then ssh | no answer; dropped |
| Radio | `iwctl station <radio> connect "<hotspot>"`, then remove the wired uplinks | egress through the radio, metric 600; no `regulatory.db` failure in `journalctl -k` |
| Boot and re-plug | reboot with no uplink attached; re-plug the tether | no wait at boot, the home bridge up; the lease back with no command |

## Who does what

- **Agent:** the block and `away`, the check, the commit; the operator's list of runs, written out.
- **Operator:** the converge, the hand check, the steps at the venue.

## Concept page

[../network.md#roaming_uplink](../network.md#roaming_uplink); the interfaces file:
[../virt.md#proxmox](../virt.md#proxmox).

## Not needed

The nft syntax, networkd's and iwd's own configuration: the role writes them whole.
