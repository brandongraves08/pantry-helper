"""Bearer authentication for the read-only MCP surface at /mcp."""

import hmac
from typing import Optional

from fastapi import HTTPException

from app.config import settings

_BEARER_PREFIX = "Bearer "


def require_mcp_token(authorization: Optional[str]) -> None:
    """Validate ``Authorization: Bearer <PANTRY_MCP_TOKEN>``.

    Raises 404 when MCP is not configured (no token set) and 401 for a
    missing, malformed, or wrong credential. The comparison is constant
    time and neither token is ever echoed in the error detail.
    """
    expected = settings.PANTRY_MCP_TOKEN
    if not expected:
        raise HTTPException(status_code=404, detail="MCP endpoint is disabled")
    if not authorization or not authorization.startswith(_BEARER_PREFIX):
        raise HTTPException(status_code=401, detail="Invalid bearer token")
    provided = authorization.removeprefix(_BEARER_PREFIX)
    if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid bearer token")
