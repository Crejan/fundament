# fundament.linux

The host-side content of fundament for Linux hosts: the roles a host's profile runs,
the modules they call, and `site_role`, which runs a site's role on its host. It
depends on `fundament.core`, which holds what runs on the controller, and calls it by
fully qualified name. Options of each role: `ansible-doc -t role`.
