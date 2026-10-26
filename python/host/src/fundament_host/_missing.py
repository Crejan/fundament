"""The one "no default given" sentinel: `None`, `""` and `[]` stay defaults a caller can ask for."""


class _NoDefault:
    __slots__ = ()

    def __repr__(self) -> str:
        return "NO_DEFAULT"

    def __bool__(self) -> bool:
        return False


NO_DEFAULT = _NoDefault()
