"""The keychain probe as a program: nothing here touches a keychain."""

REQUIRED = {
    0: "errSecSuccess",
    -25300: "errSecItemNotFound",
    -25299: "errSecDuplicateItem",
    -34018: "errSecMissingEntitlement",
    -25293: "errSecAuthFailed",
    -25291: "errSecNotAvailable",
    -25308: "errSecInteractionNotAllowed",
    -50: "errSecParam",
}


def test_help_lists_the_commands(run_tool):
    r = run_tool("probe/keychain.py", "--help")
    assert r.returncode == 0
    for word in ("add", "read", "delete", "size", "matrix", "--access-group", "--variant"):
        assert word in r.stdout


def test_code_map_resolves_the_required_codes(run_tool):
    r = run_tool("probe/keychain.py", "--codes")
    assert r.returncode == 0
    codes = dict(line.split(" ", 1) for line in r.stdout.splitlines())
    for code, name in REQUIRED.items():
        assert codes[str(code)] == name


def test_a_command_is_required(run_tool):
    r = run_tool("probe/keychain.py")
    assert r.returncode == 2 and "command is required" in r.stderr
