"""The cloud booking service: a queue in front of the provider's API.

Runs on the estate's booking host, which is where the account credential is
allowed to live; never on a host the internet reaches.

Modules: `model` (request schema, config, job state), `resolve` (constraint
resolution and the template map), `client` (the vendor SDK wrapper), `service`
(the socket server and the loop), `cli` (`fundament-booking`).
"""

from importlib.metadata import version

__version__ = version("fundament-booking")
