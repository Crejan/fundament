# desktop_kiosk

Keeps a desktop a single-user DCV seat: no logout, no user switch, a lock only on idle. XFCE, KDE
and logind are locked out; GNOME Online Accounts loads no provider.

Input: `desktop_kiosk_lock_idle_seconds`; 0 where users have no password to unlock with.

Traps: the dconf database is compiled unconditionally, never by a handler a failed run loses.
GOA 3.56 (GNOME 49) drops the provider key for `/etc/goa.conf`: past that release the file stops
doing anything, silently. `dconf` must exist, so this row runs after a desktop.
