# Where the secrets come from

| Ref | Source |
|---|---|
| `host/fw/root-password` | Chosen by the operator; written to the appliance on every converge |
| `service/issuer/dns-env` | The DNS host's account page, API token section |
| `host/retired9/wifi-psk` | The old access point's label |
| `host/anchor1/ssh-host-key` | Adopted from the live host before its first converge |
