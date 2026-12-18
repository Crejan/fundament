#!/bin/sh
# Written by fundament for the length of Unbound's install and removed after it (the role
# unbound_resolver): the package does not start its unit, the role does, under the profile it writes.
# invoke-rc.d names the service, deb-systemd-invoke the unit. Exit 101 forbids the action, 104
# leaves every other service to the default.
case "$1" in
    unbound | unbound.service) exit 101 ;;
esac
exit 104
