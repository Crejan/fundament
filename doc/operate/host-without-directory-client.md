# A host without the directory client

*Task.*

A host that runs without the directory client, on a site with a directory or a hosted one: a
development host outside the internal network, say. Root reaches it by ssh keys the site's
administrator places and removes by hand, offboarding included. The product keeps no list of who
holds root there, and `fundament person offboard` and `fundament person status` do not reach
those keys. What the model derives: [../model/people.md#a-host-without-the-directory-client](../model/people.md#a-host-without-the-directory-client).

## Files

- `catalogue/classes.yml`: the class, with `directory_client: none`. The statement wins over the
  client another of its classes implies. Where the class signs modules (it implies
  `workstation`), `shared_slots` for the [module signing key](#the-module-signing-key).
- `identity.yml`: no `access` entry for the class and no grant of a group naming it; the load
  refuses both.
- `hosts/<host>.yml`: the class.
- `policy.yml`: the flow that lets the administrators reach sshd, and what the host itself may
  reach.
- `fundament check`, `fundament flows` (the host leaves the directory's flows), commit.

```yaml
# catalogue/classes.yml
dev-rt:
  description: A realtime development host outside the internal network.
  implies: [realtime]
  directory_client: none
  shared_slots:
    dkms-mok-key: site/dev/dkms-mok-key
    dkms-mok-cert: site/dev/dkms-mok-cert
    mok-enroll-password: site/dev/mok-enroll-password
```

## Root's keys

| When | The site's administrator, by hand | See |
|---|---|---|
| before the first converge of a host the product did not install | appends the line of `public/site/automation-key.pub` to `/root/.ssh/authorized_keys` on the host: the converge logs in with that key | `fundament converge --limit <host> --check` reaches the host |
| a person gets root | appends the person's public key to `/root/.ssh/authorized_keys` on each such host | the person's `ssh root@<host>` |
| a person loses the right or leaves | removes the person's key from `/root/.ssh/authorized_keys` on each such host, and from wherever else it was placed | the person's `ssh root@<host>` is refused |

- **Not `/etc/ssh/admin_keys/root`.** Every converge writes that file whole: the site's
  automation key, on a cluster member the members' keys, and nothing else on these hosts. A line
  added there by hand is gone at the next run. sshd reads `/root/.ssh/authorized_keys` beside it,
  and no role writes that file.
- A host the product installs or creates as a guest has the automation key from the start; the
  converge keeps it.
- **No list.** A key's comment is all that says whose it is. A site that needs a list of holders
  keeps it in its own pages ([site-pages.md](site-pages.md)).
- **Root persists.** Removing a key ends that login and nothing else: what its holder left as
  root (another key, an account, a unit) stays. In doubt, install the host anew.

## Offboarding

`fundament person offboard` and `fundament person status` print one row per such host, holder
`root keys placed by hand`, state `not asked`, for every person: the product cannot tell who holds
a key. The hand step above ends it; the row stays, and so the exit code is never 0 while the site
has such a host. The rest of the offboarding: [offboard-person.md](offboard-person.md).

## The module signing key

Such a host takes a module signing key (MOK) other than the fleet's: whoever is root on it reads
the private key, and a module signed with the fleet's key loads on every host that enrolled the
certificate. One pair may serve all such hosts of a site; it need not differ per host. Nothing
refuses a fleet pair that reaches such a host: the site holds the rule, with the class's
`shared_slots` above ([../model/secrets.md#pointers](../model/secrets.md#pointers)).
`fundament secret slots` names the class's three refs; none of the fleet's resolves for the host.

The operator, once per site, with a pair made as for the fleet's
([rotate-secret.md](rotate-secret.md#bmc-installer-mok)):
`fundament secret put site/dev/dkms-mok-key --from-file F`, the same for
`site/dev/dkms-mok-cert`; the password is generated. Then per host `fundament converge --limit
<host>`, `fundament play linux.mok_enroll -e host=<host>` and a reboot through MokManager at the
console.

A host that held the fleet's pair keeps the fleet's certificate enrolled until it is removed at
the host by hand, and whoever was root there could read the fleet's private key. Installing it
anew ends the first; the second is a rotation of the fleet's pair.

## A host that ran the client before

Install it anew, or remove the client by hand. `admin_keys` refuses the host while
`/etc/sssd/ldap/client.crt`, `/etc/sssd/ldap/client.key` or `/etc/ipa/default.conf` is there.

- Hosted directory, on the host: remove the SSSD packages, `/etc/sssd` and
  `/etc/sudoers.d/fundament-grants`. At the provider: revoke the host's certificate. On the
  controller: `fundament secret rm host/<host>/ldap-client` (`fundament secret check` lists it as
  an orphan).
- The site's own directory, on the host: `ipa-client-install --uninstall`. On the directory:
  delete the host's entry. On the controller: `fundament secret rm host/<host>/join-password`
  where `secret check` lists it.
- Accounts, keys and cached credentials the client left: look at the host; nothing converges them
  away.

## What the model cannot see

The load rules that ask who has root on a host do not see keys placed by hand. A `sec: sys`
share inside `mtls` is safe only where no person has root on its clients
([../model/storage.md#transport-security](../model/storage.md#transport-security)): do not mount
one on such a host.

## Who does what

- **Agent:** the files above, the checks, the commit, the operator's list.
- **Operator:** the imports, the converge, the play.
- **The site's administrator:** root's keys, at offboarding too.

## Concept page

[../model/people.md#a-host-without-the-directory-client](../model/people.md#a-host-without-the-directory-client).
