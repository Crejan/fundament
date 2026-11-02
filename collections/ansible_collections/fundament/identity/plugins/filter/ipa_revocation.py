"""Whether IPA says a certificate is revoked, read from `ipa cert-show <serial> --raw`.

In raw mode `cert-show` prints what the CA returned and nothing IPA derives
from it. The cooked `revoked` field is one of the derived ones: IPA sets it to
"the answer carries a revocation_reason" and only when the output is not raw.
So a raw answer for a live certificate has the certificate and its serial and
no word about revocation, and a revoked one adds `revocation_reason: <n>`.

Both shapes are read: a `revoked:` line decides when one is there, otherwise
IPA's own rule is applied to the raw record. An answer that does not carry the
serial that was asked for is no answer, so the callers fail closed on it.
"""

REVOKED = "revoked"
NOT_REVOKED = "not_revoked"
UNKNOWN = "unknown"


def _fields(stdout):
    fields = {}
    for line in (stdout or "").splitlines():
        key, sep, value = line.partition(":")
        if sep:
            fields.setdefault(key.strip().lower(), value.strip())
    return fields


def ipa_cert_revocation(stdout, serial):
    """'revoked', 'not_revoked' or 'unknown' for the certificate `serial`."""
    fields = _fields(stdout)
    try:
        answered = int(fields.get("serial_number", ""), 0) == int(serial)
    except (TypeError, ValueError):
        answered = False
    if not answered:
        return UNKNOWN
    flag = fields.get("revoked", "").lower()
    if flag in ("true", "false"):
        return REVOKED if flag == "true" else NOT_REVOKED
    return REVOKED if "revocation_reason" in fields else NOT_REVOKED


def ipa_cert_show_state(result):
    """The same for one registered `ipa cert-show {{ item }} --raw` loop result."""
    if result.get("rc") != 0:
        return UNKNOWN
    return ipa_cert_revocation(result.get("stdout", ""), result.get("item"))


def ipa_live_serials(results):
    """The serials, as integers, of the loop results IPA says are not revoked."""
    return [int(r["item"]) for r in results if ipa_cert_show_state(r) == NOT_REVOKED]


class FilterModule:
    def filters(self):
        return {
            "ipa_cert_revocation": ipa_cert_revocation,
            "ipa_cert_show_state": ipa_cert_show_state,
            "ipa_live_serials": ipa_live_serials,
        }
