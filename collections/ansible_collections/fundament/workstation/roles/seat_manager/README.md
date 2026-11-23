# seat_manager

The seat manager's web application: built from its checkout on the controller by
`fundament.workstation.seat_manager_build` (`make tar`), deployed beside the running release by
`fundament-seat-manager-deploy` (unpack, `uv sync --frozen` with the kit's uv, switch `current`,
restart, keep `seat_manager_keep_releases`), run as `seat-manager.service` with the ticket of its
account, which `seat-manager-kinit.timer` renews from the account's keytab.

Inputs: a site sets `seat_manager_checkout` and, for the dashboard link,
`seat_manager_dashboard_url_template`; everything else is bound from the `seat-manager` service.

Traps: the controller needs make, tar, git and Node with npm. What rolls out is the checkout as it
stands, uncommitted changes included; a build is deployed only when its content digest differs
from the running release's. The URL prefix and the dashboard template are baked into the frontend
at build time. Without `shared_account` the program's own default applies.
