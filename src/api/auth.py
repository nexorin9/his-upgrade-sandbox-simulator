"""M8: API Authentication Middleware.

Supports X-API-Key header validation loaded from environment variable.
Skips authentication when API_KEY is not configured (development mode).
"""

from __future__ import annotations

import os
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class APIKeyAuthMiddleware(BaseHTTPMiddleware):
    """Middleware that validates X-API-Key header against configured API_KEY.

    If API_KEY environment variable is not set or empty, authentication is
    skipped (development mode). All other endpoints require valid API key.
    """

    # Paths that are always allowed without authentication
    EXEMPT_PATHS = {"/health", "/ready", "/metrics", "/docs", "/openapi.json", "/redoc"}

    def __init__(self, app, api_key: str | None = None):
        """Initialize middleware with optional API key.

        Args:
            app: The FastAPI application
            api_key: The configured API key. If None, loads from API_KEY env var.
        """
        super().__init__(app)
        self._api_key = api_key or os.getenv("API_KEY", "")
        self._enabled = bool(self._api_key)

    @property
    def api_key(self) -> str | None:
        """Get the configured API key."""
        return self._api_key if self._enabled else None

    @property
    def is_enabled(self) -> bool:
        """Check if authentication is enabled."""
        return self._enabled

    async def dispatch(self, request: Request, call_next):
        """Validate API key on protected endpoints."""
        # Skip auth for exempt paths
        if request.url.path in self.EXEMPT_PATHS or request.url.path.startswith("/docs"):
            return await call_next(request)

        # If auth is disabled (no API_KEY configured), allow all requests
        if not self._enabled:
            return await call_next(request)

        # Check X-API-Key header
        provided_key = request.headers.get("X-API-Key", "")
        if not provided_key:
            return JSONResponse(
                status_code=401,
                content={
                    "detail": "Missing X-API-Key header. "
                              "Set API_KEY environment variable and provide key in requests."
                },
            )

        if provided_key != self._api_key:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid API key."},
            )

        return await call_next(request)


def get_api_key() -> str | None:
    """Get API key from environment variable.

    Returns:
        The API_KEY value if set and non-empty, otherwise None.
    """
    key = os.getenv("API_KEY", "")
    return key if key else None


def is_auth_enabled() -> bool:
    """Check if API authentication is enabled.

    Returns:
        True if API_KEY environment variable is set and non-empty.
    """
    return bool(os.getenv("API_KEY", ""))