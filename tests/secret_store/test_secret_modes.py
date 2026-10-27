"""The file mode of a secret: one rule for `get --to-file` and `secret_file`."""

import pytest


@pytest.mark.parametrize("value, mode, warning", [
    ("0600", 0o600, None), ("0640", 0o640, None), (0o400, 0o400, None),
    ("0644", 0o644, "mode 0644 lets every local user read the file"),
])
def test_secret_mode_accepts(value, mode, warning):
    from fundament_secrets import secret_mode

    assert secret_mode(value) == (mode, warning)


@pytest.mark.parametrize("value", ["0666", "0602", "4600", "1700", "rw", "u=r", True, -1,
                                   0o17777])
def test_secret_mode_refuses(value):
    from fundament_secrets import ModeError, secret_mode

    with pytest.raises(ModeError):
        secret_mode(value)
