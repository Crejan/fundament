# Take a node to a venue

*Task.*

A travelling Proxmox node, with its guests, egresses at a venue through whatever the venue offers:
a cabled LAN, a phone's USB tether, a venue's or a phone's Wi-Fi. The node's host file states it
once; nothing per venue enters the model, no converge switches between home and away, and the
Wi-Fi passphrase stays on the node ([../network.md#roaming_uplink](../network.md#roaming_uplink)).
At the venue nobody needs the node's console: every step runs over SSH from a machine on the
node's management segment.

## Files

- `hosts/<node>.yml`: `roaming_uplink: {wired: true, wireless: true, never: [<foreign row>, ...]}`,
  `never` naming the foreign rows of the home network's ranges.
- `policy.yml` `foreign`: those rows, if the site has none yet. Which ranges they hold is the site's.
- `policy.lock`: unchanged; `fundament flows` shows no line.
- The site's own pages: the address the machine at the venue takes on the management segment, and the
  record of the hand check.

## Before the first trip

| Step | Who | Command | Expect |
|---|---|---|---|
| Edit | agent | the block in `hosts/<node>.yml`, the foreign rows | |
| Check | agent | `fundament check SITE`, `fundament flows --site SITE` | exit 0; no lock line changes |
| Dry run | operator | `fundament converge SITE --limit <node> --check --diff` | the interfaces file's one new `post-up` line on the default route's bridge, the two `.network` files, the fence table and its unit |
| Run | operator | the same without `--check` | `fundament-uplink-fence.service` active, `systemd-networkd` active, `iwd` active with a radio |
| Hand check | operator, at home | the bench simulation, [Hand check](#hand-check) | recorded with property, date, product commit, node |

## The machine at the venue

The node's guests, the site's router VM among them, start only after the pool is unlocked, so
nothing serves DHCP on the management segment until then. The machine the operator brings (the
controller or a laptop) takes its own management address by hand:

- a port on the venue switch untagged in the management VLAN, or the tag set on the machine;
- the address the site's pages state for it, for example on Linux
  `ip addr add 192.0.2.250/26 dev <port>`, on macOS
  `networksetup -setmanual "<service>" 192.0.2.250 255.255.255.192`;
- the node answers on its own management address from boot on: the interfaces file holds it
  statically.

## At the venue

From that machine, in this order. On a controller `fundament ssh` holds the automation key and pins
the node's host key, and `-t` gives the prompts a terminal; another machine uses its own login to the
node.

| Step | Command | Expect |
|---|---|---|
| Reach | `fundament ssh SITE <node> -t` | a root shell on the node |
| Unlock and start | `fundament-guests-up`, add `--vms` where the pool holds VMs | the passphrase prompt, then the guests up |
| Cable | the venue's cable into the venue adapter, never into the home dongle | a lease within seconds: `networkctl` shows the adapter `routable` |
| Tether | the phone on USB, USB tethering switched on | the same; an iPhone only once paired with the node |
| Wi-Fi | `iwctl device list`, then `iwctl station <radio> connect "<SSID>"` | the passphrase prompt on this terminal, then the radio `routable`; an open network is the typist's choice |
| Check | `networkctl`; `ip route` | a default route through the uplink, metric 200 wired or 600 radio; the home route `linkdown` |
| Converge, if wanted | `fundament converge SITE --check` on the controller | it reaches the hosts on the management segment, not through the uplink; the uplink carries only the store's remote and the mirrors |

After the event, on the node: `iwctl known-networks "<SSID>" forget`.

Back home: the home dongle plugged in again comes back outside its bridge; `ifreload -a` on the node,
or a reboot.

Not covered: a captive portal (use the phone's tether), 802.1X on a port or a Wi-Fi network (an iwd
provisioning file by hand), a venue whose DHCP server lies in the never-set (no lease; use the phone).

## Hand check

The bench simulation at home, recorded with property, date, product commit, environment and result.
On the node as root unless a step says otherwise.

| Property | Do | Expect |
|---|---|---|
| Home side unchanged | `ip route`; `networkctl`; `nft list table inet fundament_uplink`; `lldpcli show interfaces` | the default route via the home gateway, metric 0; no roaming link; the table present; only the table's ports |
| Tether takes over | plug a phone with USB tethering on; then pull the home dongle | a lease and a second default route at metric 200; then the home route `linkdown`, and from a guest behind the node's masquerade `ping` and `curl` to the internet work |
| Never-set holds | from a guest, connect to an address of a home range | `journalctl -k` shows `fundament-uplink never:`; nothing leaves the tether |
| Nothing comes in | a spare switch and a second machine running dnsmasq stand in for a venue LAN on the venue adapter; from it `nc -vz <lease> 22` and `8006`; a route to a site prefix via the lease, then ssh | no answer; dropped |
| A venue server in the never-set is refused | move dnsmasq's range and address into a home range | the offer refused in `journalctl -u systemd-networkd`, no lease |
| Radio | `iwctl station <radio> connect "<hotspot>"`, then remove the wired uplinks | egress through the radio, metric 600 |
| Boot and re-plug | reboot with no uplink attached; re-plug the tether | no wait at boot, the home bridge up; the lease back with no command |

## Who does what

- **Agent:** the block and the foreign rows, the check, the lock, the commit; the operator's list of
  runs, written out.
- **Operator:** the converge, the hand check, the steps at the venue.

## Concept page

[../network.md#roaming_uplink](../network.md#roaming_uplink); the interfaces file:
[../virt.md#proxmox](../virt.md#proxmox).

## Not needed

The nft syntax, networkd's and iwd's own configuration: the role writes them whole.
