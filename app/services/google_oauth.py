"""Google OAuth 2.0 helper using httpx (stdlib + existing dependencies only)."""

from __future__ import annotations

import os
from typing import Callable, Optional
from urllib.parse import urlencode

import httpx
from fastapi import Request

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


class GoogleOAuthError(Exception):
    """Base error for Google OAuth failures."""


class GoogleOAuthConfigError(GoogleOAuthError):
    """Raised when GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET are missing."""


class GoogleOAuthService:
    """Stateless Google OAuth 2.0 Authorization Code client reading secrets from env at call time."""

    def __init__(self, client_factory: Optional[Callable[[], httpx.Client]] = None) -> None:
        self._client_factory = client_factory or (lambda: httpx.Client(timeout=15.0))

    @staticmethod
    def get_credentials() -> tuple[str, str]:
        client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
        client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
        return client_id, client_secret

    def is_configured(self) -> bool:
        client_id, client_secret = self.get_credentials()
        return bool(client_id and client_secret)

    def build_redirect_uri(self, request: Request) -> str:
        explicit = (os.getenv("GOOGLE_REDIRECT_URI") or "").strip()
        if explicit:
            return explicit
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
        return f"{proto}://{host}/api/auth/google/callback"

    def build_authorization_url(self, request: Request, state: str) -> str:
        client_id, client_secret = self.get_credentials()
        if not client_id or not client_secret:
            raise GoogleOAuthConfigError(
                "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in environment variables."
            )
        params = {
            "client_id": client_id,
            "redirect_uri": self.build_redirect_uri(request),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def exchange_code_for_userinfo(self, code: str, redirect_uri: str) -> dict[str, str]:
        client_id, client_secret = self.get_credentials()
        if not client_id or not client_secret:
            raise GoogleOAuthConfigError(
                "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in environment variables."
            )

        try:
            with self._client_factory() as client:
                token_resp = client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                token_resp.raise_for_status()
                token_data = token_resp.json()
                access_token = token_data.get("access_token")
                if not access_token:
                    raise GoogleOAuthError("Google token response did not include an access_token.")

                info_resp = client.get(
                    GOOGLE_USERINFO_URL,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                info_resp.raise_for_status()
                info = info_resp.json()
        except GoogleOAuthError:
            raise
        except Exception as exc:
            raise GoogleOAuthError(f"Google OAuth exchange failed: {exc}") from exc

        sub = str(info.get("sub") or "").strip()
        email = str(info.get("email") or "").strip().lower()
        name = str(info.get("name") or "").strip() or email.split("@", 1)[0]
        if not sub or not email or info.get("email_verified") is False:
            raise GoogleOAuthError("Google account profile missing verified email or subject ID.")
        return {"sub": sub, "email": email, "name": name[:120]}
