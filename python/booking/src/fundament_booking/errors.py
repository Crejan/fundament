"""What a request or a booking can go wrong as.

Their own module because they are raised in one layer and caught in another:
the transport says a command timed out, this vocabulary says what that MEANS
for a booking. Keeping them here is what lets request.py and model.py both use
them without pointing at each other.
"""

from __future__ import annotations


class RequestError(ValueError):
    """A request that cannot be accepted. The message is shown to the user."""


class Stranded(Exception):
    """Preparation failed with the instance already created. The message is what
    the user reads in `fundament-booking job ls`, so it names what to do about it."""


class CloneBusy(Exception):
    """The source already has a copy in flight. Never a failure: the caller
    either waits for the next cycle or tells the user to come back."""


class Unanswered(Exception):
    """The directory did not say who is in the group. Not the same as saying
    that nobody is: whatever table stands, stays."""


class NotReady(Exception):
    """The cache a request needs has not been filled yet. Answered, not waited
    on: a socket handler must never block on the poll thread."""
