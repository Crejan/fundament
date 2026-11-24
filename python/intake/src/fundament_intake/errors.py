"""The one error the library raises: a stable code a front end can switch on, a message."""

from __future__ import annotations

# The codes, stable across releases: a front end keys its handling on them.
MODEL = "model"                      # the site does not load, or the change would not
USAGE = "usage"                      # an argument the operation cannot take
NAME_TAKEN = "name-taken"            # in use, parked, retired or in no pool
POOL_EMPTY = "pool-empty"
NO_POOL = "no-pool"
LEASE_SOURCE = "lease-source"        # the DHCP provider could not be read
NO_DRIVER = "no-driver"              # no lease source for the DHCP provider's kind
NO_BMC = "no-bmc"                    # no new BMC answers Redfish
SEVERAL_BMCS = "several-bmcs"
LOCKOUT = "lockout"                  # three refused logins in a row
NO_LOGIN = "no-login"                # no factory login works
FACTORY = "factory"                  # the factory list is missing or wrong
REDFISH = "redfish"                  # a Redfish call failed
BMC_MAC = "bmc-mac"                  # the lease MAC is not the BMC's
UNKNOWN_BOARD = "unknown-board"      # no hardware row matches the board
CPU_VARIANT = "cpu-variant"          # the CPU maps to no single hardware row
ONBOARD = "onboard"                  # an onboard port the board's row does not name
NO_ADDRESS = "no-address"            # the OS segment has no free index
INDEX_TAKEN = "index-taken"
RECORD_EXISTS = "record-exists"      # the new host's BMC login is in the store already
NO_BMC_INTERFACE = "no-bmc-interface"
BOOT = "boot"                        # the BMC refused the boot
STORE = "store"                      # the secret store could not be read or written
LOCK_EXISTS = "lock-exists"          # flows --baseline over a policy.lock the site has
NO_LOCK = "no-lock"                  # flows --apply where the site has no policy.lock
NOT_PROPOSED = "not-proposed"        # flows --accept of a row the model does not propose
UNCOMMITTED = "uncommitted"          # flows --accept on a policy.yml git does not show clean


class IntakeError(Exception):
    def __init__(self, code: str, message: str, notes: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.notes = tuple(notes)

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, "notes": list(self.notes)}
