"""Tests for the pluggable authentication-provider contract."""

from servicenow_mcp.auth.providers import AuthProvider, OAuthClientCredentials
from servicenow_mcp.utils.config import OAuthConfig


def test_oauth_client_credentials_implements_provider(mocker) -> None:
    response = mocker.MagicMock(status_code=200)
    response.json.return_value = {"access_token": "abc", "token_type": "Bearer"}
    post = mocker.patch(
        "servicenow_mcp.auth.providers.requests.post", return_value=response
    )
    provider = OAuthClientCredentials(
        OAuthConfig(client_id="id", client_secret="secret"),
        "https://instance.service-now.com",
    )

    assert isinstance(provider, AuthProvider)
    assert provider.headers()["Authorization"] == "Bearer abc"
    assert provider.describe() == "OAuth 2.0 client_credentials"
    post.assert_called_once()
