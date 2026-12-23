# ikev2_responder

The IKEv2 responder of a managed Linux host (strongSwan, swanctl), the Linux counterpart of the
appliance's (`opnsense_converge`, areas `trust` and `ipsec`): the same segments, identities and VPN
CA, so a profile on a Mac works against either. One connection `ikev2-<segment>` per vpn segment
that takes certificates (`members`), selected by the remote identity `<login>@<segment>.vpn.<base
domain>`; its pool is the segment's prefix without the host's own address in it; the clients get the
segment's resolvers and the site's private domains they answer (INTERNAL_DNS_DOMAIN, RFC 8598). A
client is admitted by the VPN CA and the online signer under it, never the site CA. The server's certificate is the host's (`host_tls`, the site CA's, for its
public name).

Inputs: bound `ikev2_responder_server_id`, `_connections`, `_addresses`, `_authorities`, `_crl`,
`_hold`, `_kit_prefix`, `_forward`, `_masquerade`, `_key_exchange`, `_hybrid`;
`ikev2_responder_packages`, `_timeout`.

Traps:

- swanctl runs under an enforcing AppArmor profile that reads `/etc/swanctl/**` only, and AppArmor
  mediates a link's target: the role adds the host's pair to the profile's local file and loads it, or
  the daemon would start with no server credential.
- On a kernel that mediates unix sockets (`/sys/kernel/security/apparmor/features/network/af_unix`) a
  profile that names no abi gets no unix socket, not even the vici socket of its own daemon
  (`Permission denied` from `swanctl --load-all`, audit: `failed protocol match`); no rule of the local
  file helps, since the parser compiles the profile against the older features Debian pins. The role
  writes `abi <abi/4.0>,` at the head of the profile and loads it, unless the profile names an abi.
- `swanctl` prints `plugin '<name>': failed to load` lines at every call, and that is expected. The
  role leaves `load` of `/etc/strongswan.d/swanctl.conf` unset, so swanctl tries the list compiled into
  it (read from Debian's strongSwan 6.0.1), which names plugins the packages do not ship (for example
  `ldap`, `pkcs11`, `pkcs12`, `pgp`, `gmp`, `curve25519`, `chapoly`, `curl`, `test-vectors`; the hashes and
  ciphers come from `openssl`). Which names are in the lines also depends on whether apt installed the
  recommended `libstrongswan-standard-plugins`. A line for a plugin the model needs would show as a
  failure of `swanctl --load-all` itself, which the role checks. Not limited by a `load` line, since a
  list that drops a plugin the daemon's credentials need is a behaviour change no host has shown safe.
- macOS sends no certificate request, so `send_cert` is `always`; strongSwan's default sends none
  and the Mac fails with "No certificate payload received". Never reset it.
- With a signer (`_crl`) strongSwan runs only while a current revocation list is held, since it
  admits a certificate while it holds none: `fundament-ikev2-crl` (the host kit) is the unit's
  `ExecCondition`, and the converge, `fundament ca revoke` (`converge_crl.yml`) and a 5 minute timer
  run its `refresh`, which places a new list and starts or stops the unit. A converge passes while
  no signer answers and says that the responder admits nobody; a revocation run fails then. A list
  the daemon would ignore (no authority key identifier, another authority's, not the signer's
  signature, lapsed) is refused before it is placed, with its reason. A check run does not place a signer certificate that
  changed (a renewal), so it hands the new one to the program on stdin and judges the list by it, as the
  real run will; a real run judges by the host's own.
- With a signer the first start is a converge's, never the timer's: while the host holds no list the
  role leaves the unit disabled, so the timer places lists and starts nothing. A running responder
  shuts public SSH, which a cloud start still needs for the controller's first certificate.
- On a directory site without a signer (`_hold`) the first start waits until `public/realm-ca.pem`
  is committed: a drop-in keeps the unit down, so public SSH stays the way in to the directory. A
  responder this role already let start is never held again.
- `revocation = ifuri` refuses every certificate once the list lapsed. `strict` refuses every client
  (no list exists for the signer's own certificate), `relaxed` admits past a lapsed list.
- The forward chain is an nftables table `inet fundament_ikev2` of this role: a drop for a pool's address
  that did not come out of its tunnel (forged), what a flow from a pool allows, then a drop for the rest
  to and from a pool. It cannot override a drop of another
  firewall, so the host's must leave `FORWARD` open (the class `cloud-hub`; ufw's drops, and the load
  refuses the pair). A pool's traffic to the internet leaves translated to the host's address; toward
  the site's own segments it is not, and the destination routes the pool back.
- The tunnel carries what the policy lets a pool reach and the host's own addresses its flows name (a
  flow to the host's ssh: the hub's firewall admits it for what came out of the tunnel); with no flow from
  the pool, only the host (`local_ts` is left at strongSwan's `dynamic`). A flow from several pools
  counts for each of them. A flow toward a host name (`fqdn`) renders nothing here, as on a host's
  own firewall: a name is no address for a selector or a forward row, and the appliance resolves it.
- The private domains travel as pool attribute `25` of `swanctl.conf`, one attribute per domain,
  beside `dns` and only where a resolver is pushed (the RFC lets a responder send one only with
  a resolver). Whether a client acts on them is the client's; the built-in client of macOS 27 does
  (read at a site on 2026-12-23: `scutil --dns` shows a supplemental resolver per domain on the
  tunnel interface, and the IKE_AUTH response in the responder's journal carries the domains), so
  a profile needs none. The same list is stated for every pool of the host.
- The host's certificate and key are linked, not copied: a renewal by `host_tls` is the next load's.
  A load (`swanctl --load-all`) runs on a change only and does not end live tunnels; a connection the
  model no longer states is unloaded, its sessions stay until they end.
- The pool is IPv4; `prefix6` is not handed out. The segment's gateway row sits on an `ipsec`
  interface. strongSwan configures no address, so the unit `fundament-ikev2-address` makes that
  interface a dummy link holding the gateway address of each pool: the address a client is handed as
  the host's resolver. A pool leaves it out (a subnet would hand it to the first client). A renamed
  interface leaves the old link until the next boot.
- A host that is a responder also runs `wg_fallback_ssh` (the profile table, no class): public SSH is
  open while the unit `strongswan` is not active and closed while it is, the way in when the pool the
  controller may sit on ends. A cloud VM's public name is no name of the resolver; the load reads it
  from the host's own `names` and refuses a name no public record answers.
- Offered, in this order, never strongSwan's `default` (3DES and SHA-1 on 6.0.x): the hybrid IKE
  proposal `aes256gcm16-prfsha256-x25519-ke1_mlkem768` where `_hybrid` says the daemon provides
  ML-KEM, then `aes256gcm16-prfsha256-x25519`, then `aes256-sha256-modp2048` (what macOS offers
  without a profile naming any); `_key_exchange: required` keeps the first alone. ESP:
  `aes256gcm16-x25519-modpnone`, then `aes256-sha256-modpnone`; no ESP proposal asks for ML-KEM, the
  IKE SA's hybrid covers its children. The hybrid is asked of the running daemon
  (`swanctl --list-algs`, `ML_KEM_768`); a daemon that is down is not asked, and the check that
  every connection is listed then fails on a proposal it cannot take. The Mac connecting is a hand check.
