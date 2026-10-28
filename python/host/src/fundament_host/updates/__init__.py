"""The updates domain: what the unattended updater leaves behind, read and acted on.

`collect` is the pending-update collector (`fundament-updates-collect`), `restart` the
restart pass after every transaction (`fundament-restart-pass`). Both bind their
binaries over the system path; a test hands them fakes by absolute path.
"""
