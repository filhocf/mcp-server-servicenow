"""Browser-session authentication tests; no real browser or login required."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from servicenow_mcp.auth.browser_session import (
    BrowserSession,
    BrowserSessionConfig,
    CaptureInProgress,
    SessionExpired,
)


INSTANCE = "https://suporte.dataprev.gov.br"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


def _session(path: Path, expires_delta: timedelta = timedelta(hours=1)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "instance_url": INSTANCE,
                "cookies": [{"name": "JSESSIONID", "value": "abc"}],
                "user_token": "token",
                "user_agent": UA,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "expires_at": (datetime.now(timezone.utc) + expires_delta).isoformat(),
            }
        )
    )
    os.chmod(path, 0o600)


def test_expired_session_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    _session(path, timedelta(minutes=-1))
    auth = BrowserSession(BrowserSessionConfig(INSTANCE, session_path=path))

    with pytest.raises(SessionExpired):
        auth.ensure_valid()


def test_concurrent_capture_is_blocked_by_lock(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    auth = BrowserSession(BrowserSessionConfig(INSTANCE, session_path=path))
    auth.lock_path.parent.mkdir(parents=True, exist_ok=True)
    auth.lock_path.write_text("already capturing")

    with pytest.raises(CaptureInProgress):
        auth.capture()


def test_session_file_is_written_with_0600(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    auth = BrowserSession(BrowserSessionConfig(INSTANCE, session_path=path))
    auth._save(
        cookies=[{"name": "JSESSIONID", "value": "abc"}],
        user_token="token",
        user_agent=UA,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    assert path.stat().st_mode & 0o777 == 0o600


def test_capture_waits_for_api_200_and_extracts_cdp_cookies(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    process = MagicMock()
    process.poll.return_value = None
    cdp = MagicMock()
    cdp.user_agent.return_value = UA
    cdp.cookies.return_value = [
        {
            "name": "JSESSIONID",
            "value": "abc",
            "domain": "suporte.dataprev.gov.br",
            "expires": (datetime.now(timezone.utc) + timedelta(hours=2)).timestamp(),
        },
        {"name": "g_ck", "value": "csrf", "domain": ".dataprev.gov.br"},
        {"name": "foreign", "value": "x", "domain": "example.com"},
    ]
    launcher = MagicMock(return_value=process)
    responses = [MagicMock(status_code=401), MagicMock(status_code=200)]
    http_get = MagicMock(side_effect=responses)
    sleeps: list[float] = []
    auth = BrowserSession(
        BrowserSessionConfig(INSTANCE, session_path=path, poll_interval=0),
        launcher=launcher,
        cdp_factory=lambda _port: cdp,
        http_get=http_get,
        sleeper=sleeps.append,
    )

    auth.capture()

    assert http_get.call_count == 2
    assert auth.headers()["X-UserToken"] == "csrf"
    assert "JSESSIONID=abc" in auth.headers()["Cookie"]
    assert "foreign" not in auth.headers()["Cookie"]
    process.terminate.assert_called_once()


def test_python_requests_user_agent_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    auth = BrowserSession(BrowserSessionConfig(INSTANCE, session_path=path))

    with pytest.raises(ValueError, match="browser User-Agent"):
        auth._save(
            cookies=[{"name": "JSESSIONID", "value": "abc"}],
            user_token="token",
            user_agent="python-requests/2.32.3",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )


def test_chrome_uses_dedicated_profile_and_configurable_non_9222_port(
    tmp_path: Path,
) -> None:
    path = tmp_path / "session.json"
    process = MagicMock()
    launcher = MagicMock(return_value=process)
    cdp = MagicMock()
    cdp.user_agent.return_value = UA
    cdp.cookies.return_value = [
        {"name": "g_ck", "value": "csrf", "domain": "suporte.dataprev.gov.br"}
    ]
    response = MagicMock(status_code=200)
    auth = BrowserSession(
        BrowserSessionConfig(
            INSTANCE,
            session_path=path,
            cdp_port=9333,
            profile_dir=tmp_path / "chrome-profile",
            poll_interval=0,
        ),
        launcher=launcher,
        cdp_factory=lambda _port: cdp,
        http_get=MagicMock(return_value=response),
        sleeper=lambda _: None,
    )

    auth.capture()

    command = launcher.call_args.args[0]
    assert "--remote-debugging-port=9333" in command
    assert f"--user-data-dir={tmp_path / 'chrome-profile'}" in command
    assert "9222" not in " ".join(command)
