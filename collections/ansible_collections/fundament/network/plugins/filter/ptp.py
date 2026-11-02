"""The ptp role's port rows, from its `ptp_ports` map."""


def ptp_rows(ports):
    return [{"port": port, **(spec or {})} for port, spec in (ports or {}).items()]


class FilterModule:
    def filters(self):
        return {"ptp_rows": ptp_rows}
