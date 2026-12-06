"""`fundament clients`: the registration list of an external issuer's clients."""

from __future__ import annotations

from pathlib import Path

from fundament_cli import clients

HOSTED = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example-hosted"


def test_the_list_names_each_client_with_its_redirects_and_slots(capsys):
    assert clients.main(["--site", str(HOSTED)]) == 0
    out, err = capsys.readouterr()
    assert out.splitlines() == [
        "client handbook (gate, oidc, confidential)",
        "  redirect https://handbook.example.org/oauth2/callback",
        "  origin https://handbook.example.org",
        "  id service/handbook/oidc-client-id",
        "  secret service/handbook/oidc-client-secret",
        "client chat (sso, oidc, confidential)",
        "  redirect https://chat.example.org/complete/oidc/",
        "  origin https://chat.example.org",
        "  id service/chat/oidc-client-id",
        "  secret service/chat/oidc-client-secret",
        "client dashboards (sso, oidc, confidential)",
        "  redirect https://dash.example.org/login/google",
        "  origin https://dash.example.org",
        "  id service/dashboards/oidc-client-id",
        "  secret service/dashboards/oidc-client-secret",
        "client portal-guest (portal, oidc, confidential)",
        "  user type Internal",
        "  redirect https://portal.example.org",
        "  origin https://portal.example.org",
        "  logout https://portal.example.org/bye",
        "  secret site/portal/guest/oidc-client-secret"]
    assert "register at https://accounts.example.org by hand" in err
