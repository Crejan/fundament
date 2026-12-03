# fundament.workstation

The roles of a person's machine and what serves it: the desktops, the GPU driver, DCV and its
license server, realtime development, the tools people build with. Depends on `fundament.core` and
`fundament.linux` (`boot` owns the kernel, `dkms_signing` the MOK), and on `fundament.edge` for the
gate's pinned `oauth2-proxy`. Mechanism, inputs and what a
site provides: `doc/workstation.md`; options of each role: `ansible-doc -t role`.

| Class | Profile | Roles |
|---|---|---|
| `workstation` (linux) | `workstation` | `realtime_limits`, `rt_tools`, `developer`, `user_proxy` |
| `desktop` | `desktop` | `gnome_desktop`, `kde_desktop`, `nvidia_desktop`, `workstation_tools`, `dcv_server`, `desktop_kiosk`, `dcv_exporter` |
| `realtime` | `realtime` | `realtime_tuning`, `ethercat_cap` |
| `camera-host` | `camera-host` | `gige_camera` |
| `license-server` | `license-server` | `dcv_license_server` |
| a `seat-manager` service | `base` | `seat_manager` |
| a `place` service | `base` | `place` |
| a `player` service | `base` | `player` |

No playbook: the source's driver refresh is the converge of `nvidia_desktop` by tag.
