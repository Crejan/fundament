# dkms_signing

Signs DKMS modules with the site's MOK, so third-party drivers load under Secure Boot.
Lifecycle action: `playbooks/mok_enroll.yml` (variable `host`) queues the import.

Inputs: bound `dkms_signing_key_ref`, `dkms_signing_certificate_ref` (slots `host/<host>/dkms-mok-key`
and `dkms-mok-cert`, PEM; `shared_slots` points them at one site key);
`dkms_signing_timeout`; `dkms_signing_enroll` (hardware row); `dkms_signing_enroll_password`.

Traps: the import is followed by a reboot through MokManager and moves the measured PCRs.
The sign helper resolves `sign-file` from the running kernel's headers, so a module built
for a newly installed kernel before the reboot is signed with the old kernel's tool. A
firmware update may drop the MOK: run `mok_enroll` again.
