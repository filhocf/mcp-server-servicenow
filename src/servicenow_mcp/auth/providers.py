"""Pluggable authentication providers."""

from __future__ import annotations

import base64
from typing import Protocol, runtime_checkable

import requests

from servicenow_mcp.utils.config import OAuthConfig, TokenEndpointAuthMethod


@runtime_checkable
class AuthProvider(Protocol):
    """Authentication contract used by ServiceNow HTTP clients."""

    def headers(self) -> dict[str, str]: ...

    def ensure_valid(self) -> None: ...

    def describe(self) -> str: ...


class OAuthClientCredentials:
    """OAuth client_credentials provider, preserving the existing behavior."""

    def __init__(self, config: OAuthConfig, instance_url: str) -> None:
        self.config = config
        self.instance_url = instance_url.rstrip("/")
        self.token: str | None = None
        self.token_type = "Bearer"

    def _fetch(self) -> None:
        token_url = self.config.token_url or f"{self.instance_url}/oauth_token.do"
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        data = {"grant_type": "client_credentials"}
        if (
            self.config.token_endpoint_auth_method
            == TokenEndpointAuthMethod.CLIENT_SECRET_POST
        ):
            data.update(
                client_id=self.config.client_id,
                client_secret=self.config.client_secret,
            )
        elif (
            self.config.token_endpoint_auth_method
            == TokenEndpointAuthMethod.CLIENT_SECRET_BASIC
        ):
            credentials = (
                f"{self.config.client_id}:{self.config.client_secret}".encode()
            )
            headers["Authorization"] = f"Basic {base64.b64encode(credentials).decode()}"
        response = requests.post(token_url, headers=headers, data=data)
        if response.status_code != 200:
            raise ValueError(
                f"Failed to get OAuth token: {response.status_code} {response.text}"
            )
        payload = response.json()
        self.token = payload["access_token"]
        self.token_type = payload.get("token_type", "Bearer")

    def ensure_valid(self) -> None:
        if not self.token:
            self._fetch()

    def headers(self) -> dict[str, str]:
        self.ensure_valid()
        return {"Authorization": f"{self.token_type} {self.token}"}

    def describe(self) -> str:
        return "OAuth 2.0 client_credentials"
