# Keep the appliance's firmware current

*Task.*

The appliance's play reports its firmware status in one line of every run
([../observability.md#the-appliances-firmware](../observability.md#the-appliances-firmware)):
`firmware: current`, `firmware: update pending: ...`, `firmware: upgrade to <release> pending`,
or `firmware: unknown: <why>`. The operator updates by hand; the product only reports. There is
no alert.

## Files

None in the site.

## Steps

| Step | Who | Where | What | Expect |
|---|---|---|---|---|
| 1, once per appliance | operator | appliance GUI, System, Settings, Cron | add a job: minute `0`, hour `3`, every day, command `Firmware update check` | the job listed, enabled; from the next day the line shows a check of that night |
| 2 | operator | site checkout | `fundament play SITE network.opnsense_converge -e fundament_firewall=<appliance> --check` | among the first lines of the run, `firmware: ...` |
| 3, when the line says pending | operator | appliance GUI, System, Firmware, Status | update off-hours; an update may reboot the appliance, an upgrade to a new release does | after the reboot the line says unknown (no check since the appliance started) until the next night's check, then `current` |

A delivered appliance with a licence gets its subscription key from the same run
([../network.md#the-subscription-key](../network.md#the-subscription-key)); the update to the
business packages is step 3.

## When the line says unknown

| Why | What to do |
|---|---|
| no check since the appliance started | wait for the night's check, or System, Firmware, Status, Check for updates |
| the last check is N days old | step 1: the cron job is missing or off |
| the last check failed, or connection or repository not ok | System, Firmware, Settings: the mirror; the appliance's path to it |
| the last check is not dated in the site's zone | the appliance's time zone (System, Settings, General) is not `timezone` of `site.yml` |
| no answer, or HTTP 401 | the play's own path and key: the rest of the run fails the same way |

## Who does what

- **Agent:** nothing in the site; it may read the line in a run's output.
- **Operator:** the cron job once, the runs, the updates.

## Concept page

[../observability.md#the-appliances-firmware](../observability.md#the-appliances-firmware).

## Not needed

A key or account for the read: the play's own key reads it. `pkg audit`: it flags packages
OPNsense has already patched.
