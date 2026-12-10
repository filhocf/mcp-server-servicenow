"""Federated browser-session authentication using system Chrome and CDP."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import certifi
import requests

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class BrowserSessionError(RuntimeError):
    """Base browser-session failure."""


class SessionExpired(BrowserSessionError):
    """Stored browser session is expired."""


class CaptureInProgress(BrowserSessionError):
    """Another browser capture owns the lock."""


@dataclass(frozen=True)
class BrowserSessionConfig:
    instance_url: str
    session_path: Path = Path.home() / ".config/servicenow-mcp/session.json"
    profile_dir: Path = Path.home() / ".config/servicenow-mcp/chrome-profile"
    cdp_port: int = 9333
    timeout: int = 300
    poll_interval: float = 2.0
    keep_open: bool = False
    chrome_binary: str | None = None
    ca_bundle: str | None = None

    def __post_init__(self) -> None:
        if self.cdp_port == 9222:
            raise ValueError("CDP port 9222 is reserved; choose another port")


class CDPClient:
    """Minimal Chrome DevTools Protocol client for cookie capture."""

    def __init__(self, port: int) -> None:
        self.port = port

    def _json(self, path: str) -> Any:
        with urllib.request.urlopen(  # noqa: S310 - loopback-only CDP endpoint
            f"http://127.0.0.1:{self.port}{path}", timeout=2
        ) as response:
            return json.load(response)

    def _websocket(self):
        try:
            from websocket import create_connection
        except ImportError as exc:
            raise BrowserSessionError(
                "Browser login requires the 'websocket-client' package"
            ) from exc
        tabs = self._json("/json")
        page = next((tab for tab in tabs if tab.get("type") == "page"), None)
        if not page:
            raise BrowserSessionError("Chrome CDP has no page target")
        return create_connection(page["webSocketDebuggerUrl"], timeout=5)

    def _command(self, method: str, params: dict[str, Any] | None = None) -> Any:
        websocket = self._websocket()
        try:
            websocket.send(
                json.dumps({"id": 1, "method": method, "params": params or {}})
            )
            while True:
                payload = json.loads(websocket.recv())
                if payload.get("id") == 1:
                    if "error" in payload:
                        raise BrowserSessionError(str(payload["error"]))
                    return payload.get("result", {})
        finally:
            websocket.close()

    def cookies(self) -> list[dict[str, Any]]:
        return self._command("Network.getAllCookies").get("cookies", [])

    def user_agent(self) -> str:
        return (
            self._command(
                "Runtime.evaluate",
                {"expression": "navigator.userAgent", "returnByValue": True},
            )
            .get("result", {})
            .get("value", DEFAULT_USER_AGENT)
        )


class BrowserSession:
    """Persisted ServiceNow browser session captured after federated SSO."""

    def __init__(
        self,
        config: BrowserSessionConfig,
        *,
        launcher: Callable[[list[str]], Any] = subprocess.Popen,
        cdp_factory: Callable[[int], Any] = CDPClient,
        http_get: Callable[..., Any] = requests.get,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.launcher = launcher
        self.cdp_factory = cdp_factory
        self.http_get = http_get
        self.sleeper = sleeper
        self.lock_path = config.session_path.with_suffix(".lock")

    @property
    def host(self) -> str:
        return urlparse(self.config.instance_url).hostname or ""

    @property
    def validation_url(self) -> str:
        return f"{self.config.instance_url.rstrip('/')}/api/now/table/sys_user?sysparm_limit=1"

    def _load(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.config.session_path.read_text())
        except (FileNotFoundError, json.JSONDecodeError) as exc:
            raise SessionExpired(
                "No usable browser session; run servicenow-mcp login"
            ) from exc
        if payload.get("instance_url", "").rstrip(
            "/"
        ) != self.config.instance_url.rstrip("/"):
            raise SessionExpired(
                "Stored session belongs to a different ServiceNow instance"
            )
        expires_at = datetime.fromisoformat(payload["expires_at"])
        if expires_at <= datetime.now(timezone.utc):
            raise SessionExpired(
                "Browser session has expired; run servicenow-mcp login"
            )
        return payload

    def ensure_valid(self) -> None:
        self._load()

    def headers(self) -> dict[str, str]:
        payload = self._load()
        cookie_header = "; ".join(
            f"{cookie['name']}={cookie['value']}" for cookie in payload["cookies"]
        )
        return {
            "Cookie": cookie_header,
            "X-UserToken": payload["user_token"],
            "User-Agent": payload["user_agent"],
        }

    def describe(self) -> str:
        return "Federated browser session"

    def status(self) -> str:
        try:
            payload = self._load()
        except SessionExpired as exc:
            return f"invalid: {exc}"
        return f"valid until {payload['expires_at']} ({self.config.session_path})"

    def _save(
        self,
        *,
        cookies: list[dict[str, Any]],
        user_token: str,
        user_agent: str,
        expires_at: datetime,
    ) -> None:
        if "Mozilla/" not in user_agent or "python-requests" in user_agent.lower():
            raise ValueError("A browser User-Agent is required for ServiceNow sessions")
        payload = {
            "instance_url": self.config.instance_url.rstrip("/"),
            "cookies": [
                {"name": item["name"], "value": item["value"]} for item in cookies
            ],
            "user_token": user_token,
            "user_agent": user_agent,
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
        }
        self.config.session_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.config.session_path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(payload, stream, indent=2)
            stream.write("\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.config.session_path)
        os.chmod(self.config.session_path, 0o600)

    def _browser_headers(self, user_agent: str) -> dict[str, str]:
        base = self.config.instance_url.rstrip("/")
        return {
            "User-Agent": user_agent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "Origin": base,
            "Referer": f"{base}/",
        }

    def _ca_bundle(self) -> str:
        return (
            self.config.ca_bundle
            or os.environ.get("SERVICENOW_CA_BUNDLE")
            or certifi.where()
        )

    def _chrome_binary(self) -> str:
        candidate = self.config.chrome_binary or os.environ.get(
            "SERVICENOW_CHROME_BINARY"
        )
        if candidate:
            return candidate
        for name in (
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
        ):
            found = shutil.which(name)
            if found:
                return found
        raise BrowserSessionError(
            "System Chrome was not found; set SERVICENOW_CHROME_BINARY"
        )

    def capture(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            lock_descriptor = os.open(
                self.lock_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
        except FileExistsError as exc:
            raise CaptureInProgress(
                f"A browser-session capture is already running ({self.lock_path})"
            ) from exc
        os.write(lock_descriptor, str(os.getpid()).encode())
        os.close(lock_descriptor)
        process = None
        try:
            self.config.profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            command = [
                self._chrome_binary(),
                f"--remote-debugging-port={self.config.cdp_port}",
                f"--user-data-dir={self.config.profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                f"{self.config.instance_url.rstrip('/')}/login.do",
            ]
            process = self.launcher(command)
            deadline = time.monotonic() + self.config.timeout
            cdp = self.cdp_factory(self.config.cdp_port)
            while time.monotonic() < deadline:
                try:
                    all_cookies = cdp.cookies()
                    user_agent = cdp.user_agent()
                except Exception:
                    self.sleeper(self.config.poll_interval)
                    continue
                cookies = [
                    item
                    for item in all_cookies
                    if item.get("domain", "").lstrip(".") == self.host
                    or self.host.endswith("." + item.get("domain", "").lstrip("."))
                ]
                token_cookie = next(
                    (item for item in cookies if item.get("name") == "g_ck"), None
                )
                if not cookies or not token_cookie:
                    self.sleeper(self.config.poll_interval)
                    continue
                cookie_header = "; ".join(
                    f"{item['name']}={item['value']}" for item in cookies
                )
                response = self.http_get(
                    self.validation_url,
                    headers={
                        **self._browser_headers(user_agent),
                        "Cookie": cookie_header,
                        "X-UserToken": token_cookie["value"],
                    },
                    timeout=30,
                    verify=self._ca_bundle(),
                )
                if response.status_code == 200:
                    finite_expiries = [
                        datetime.fromtimestamp(float(item["expires"]), timezone.utc)
                        for item in cookies
                        if item.get("expires") and float(item["expires"]) > 0
                    ]
                    expires_at = (
                        min(finite_expiries)
                        if finite_expiries
                        else datetime.now(timezone.utc) + timedelta(hours=8)
                    )
                    self._save(
                        cookies=cookies,
                        user_token=token_cookie["value"],
                        user_agent=user_agent,
                        expires_at=expires_at,
                    )
                    return
                self.sleeper(self.config.poll_interval)
            raise BrowserSessionError(
                "Timed out waiting for SSO completion and Table API HTTP 200"
            )
        finally:
            self.lock_path.unlink(missing_ok=True)
            if process is not None and not self.config.keep_open:
                process.terminate()
