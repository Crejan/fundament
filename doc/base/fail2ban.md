# The fail2ban role

`fundament.linux.fail2ban` runs a jail on sshd where sshd is reached from
beyond the host's own segments (predicate `ssh_beyond_segment`,
[../model/roles.md#predicates](../model/roles.md#predicates)). Phase
`harden`: a jail installed before the management path is final can ban
the operator. Both OS families; on RedHat the package comes from EPEL,
which the site enables.

Inputs: `meta/argument_specs.yml`; bound: `fail2ban_ignore`, from
`policy.admin_sources(site)` through `bind_fail2ban`. Plain options with
mechanism defaults: `fail2ban_bantime`, `fail2ban_findtime`,
`fail2ban_maxretry`, `fail2ban_banaction` (choices: the keys of
`fail2ban_actions`, today `nftables` only, until the firewall renderer
binds it). Constants (`vars/main.yml`): loopback, never banned whatever
the site lists, and per ban action fail2ban's action names and the
firewall package.

## Order of a converge

1. **Guard**: the ignore list is prefixes, the times and retries positive,
   the ban action known.
2. fail2ban and the firewall its bans go into: a ban action without its
   firewall bans nothing.
3. `jail.local`: the times, `ignoreip` (loopback and the admin sources),
   both ban actions, and `[sshd]` on the systemd backend.
4. Enabled and started; a changed file restarts it.

## What the predicate means for a site

The controller's own reach flow counts as beyond the segment, so most
hosts get the jail. The ignore list protects the controller only when the
site's `admin-sources` group includes the controller's source. Whether
that source should join the ignore list by derivation is open
([../decisions/2026-10-28-base-roles.md#open](../decisions/2026-10-28-base-roles.md#open)).
