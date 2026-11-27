# cloud_node_image

The substrate of a rented GPU node's golden image, baked on a builder: base packages, the runtime tree
under `/opt/fundament-node`, root's durable keys, the netplan pin, the projected identity wiring,
self-service sudo, the boot units. The user layer is `playbooks/tasks/user_layer.yml`, shared by the
bake and the in-place update. De-personalising is `tasks/depersonalize.yml`, the bake's last step.

Inputs: `cloud_node_image_admin_keys`, `cloud_node_image_sudo_group`, bound; the package lists.

Traps: never give a node a realm-membership role. Root's key file is the only path sshd reads for root
once the drop-in landed, and de-personalise keeps it. The netplan pin precedes the desktop: its
NetworkManager file would migrate the uplink and leave it dead on a booted node. The provider's
interface (DHCP or a provider-assigned address, which the model lists as such) is the provider's
netplan; the role adds only the renderer pin and no model-driven network writer runs on a node. Flush handlers before
de-personalising, which removes the host keys an sshd reload needs. `fundament-depersonalize` is on
every node and destroys; it refuses without `--yes` and aborts on a failed unmount.
