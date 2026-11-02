"""The proof a host's keytab works: a ticket for its host principal from the keytab, shared
by the join (ipa_join) and every later run (krb5_host_ticket)."""

from __future__ import annotations

KINIT = "/usr/bin/kinit"
KEYTAB = "/etc/krb5.keytab"
# MIT krb5's texts (LC_ALL=C) for "no KDC answered" and "no KDC is known": the key was
# never put to the test, so nothing about the enrolment follows from the failure.
UNREACHABLE = ("Cannot contact any KDC", "Cannot find KDC", "Cannot resolve network address")


def verify_argv(fqdn, realm):
    """kinit -k into a memory cache that dies with kinit: nothing is written."""
    return [KINIT, "-k", "-t", KEYTAB, "-c", "MEMORY:fundament-join",
            f"host/{fqdn}@{realm}"]


# MIT krb5's text when the host's clock and the KDC's differ by more than the allowed skew:
# the key was refused for the time, never judged, so nothing is re-armed.
SKEW = "Clock skew too great"


def unreachable(err):
    return any(text in err for text in UNREACHABLE)


def skewed(err):
    return SKEW in err


def skew_msg(fqdn, realm, rc):
    return (f"the KDC of {realm} refused kinit -k for host/{fqdn}@{realm} for clock skew "
            f"(exited {rc}): the host's clock differs from the KDC's by more than the allowed "
            "skew. The keytab was not judged and the host stays as it is; this is no reason to "
            "re-arm or disable the entry. Fix the host's time (its NTP source), then converge "
            "again")


def unreachable_msg(fqdn, realm, rc):
    return (f"no KDC of {realm} answered kinit -k for host/{fqdn}@{realm} (exited {rc}): the "
            "keytab was not put to the test and the host stays as it is; this is no reason "
            "to re-arm or disable the entry. Converge again once the directory's servers "
            "are reachable from the host")
