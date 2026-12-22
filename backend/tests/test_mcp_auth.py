"""Bearer auth for the read-only MCP surface."""

import pytest
from fastapi import HTTPException

from app.mcp import auth


@pytest.mark.parametrize(
    "header,code",
    [
        (None, 401),
        ("Bearer nope", 401),
        ("Bearer secret-token-extra", 401),
        # A raw token without the Bearer scheme is not a bearer credential.
        ("secret-token", 401),
    ],
)
def test_rejects_bad_tokens(monkeypatch, header, code):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token(header)
    assert exc.value.status_code == code


def test_accepts_correct_token(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    assert auth.require_mcp_token("Bearer secret-token") is None


def test_disabled_when_unset(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", None)
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token("Bearer anything")
    assert exc.value.status_code == 404


def test_rejection_does_not_echo_token(monkeypatch):
    monkeypatch.setattr(auth.settings, "PANTRY_MCP_TOKEN", "secret-token")
    with pytest.raises(HTTPException) as exc:
        auth.require_mcp_token("Bearer wrong-token")
    assert "secret-token" not in str(exc.value.detail)
    assert "wrong-token" not in str(exc.value.detail)
