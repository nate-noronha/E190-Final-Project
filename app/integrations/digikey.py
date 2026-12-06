"""
DigiKey Product Information v4 API client for BOM pricing, datasheets, and pinouts.

Reads DIGIKEY_CLIENT_ID and DIGIKEY_CLIENT_SECRET exclusively from environment
variables at call time (never hardcoded, never read at module import).
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Optional

import httpx

DIGIKEY_PROD_BASE = "https://api.digikey.com"
DIGIKEY_SANDBOX_BASE = "https://sandbox-api.digikey.com"

_PINOUT_PARAM_HINTS = (
    "package",
    "case",
    "pin",
    "number of i/o",
    "i/o",
    "core processor",
    "voltage - supply",
    "supply voltage",
    "interface",
    "mounting type",
    "speed",
    "memory",
    "current - output",
)


class DigiKeyServiceError(Exception):
    """Base error for DigiKey API failures."""

    error_code: str = "DIGIKEY_ERROR"


class DigiKeyConfigurationError(DigiKeyServiceError):
    error_code = "DIGIKEY_NOT_CONFIGURED"


class DigiKeyNetworkError(DigiKeyServiceError):
    error_code = "DIGIKEY_NETWORK_ERROR"


class DigiKeyRateLimitError(DigiKeyServiceError):
    error_code = "DIGIKEY_RATE_LIMIT"


def extract_pinout_summary(product: dict[str, Any]) -> Optional[str]:
    """Build a concise pinout/electrical summary from DigiKey v4 product Parameters."""
    params = product.get("Parameters")
    if not isinstance(params, list) or not params:
        return None

    highlights: list[str] = []
    for p in params:
        if not isinstance(p, dict):
            continue
        pname = str(p.get("ParameterText") or p.get("Parameter") or "").strip()
        pval = str(p.get("ValueText") or p.get("Value") or "").strip()
        if not pname or not pval or pval == "-":
            continue
        pname_l = pname.lower()
        if any(hint in pname_l for hint in _PINOUT_PARAM_HINTS):
            highlights.append(f"{pname}: {pval}")
        if len(highlights) >= 5:
            break

    if not highlights:
        # Fallback to first 3 non-empty parameters
        for p in params:
            if not isinstance(p, dict):
                continue
            pname = str(p.get("ParameterText") or p.get("Parameter") or "").strip()
            pval = str(p.get("ValueText") or p.get("Value") or "").strip()
            if pname and pval and pval != "-":
                highlights.append(f"{pname}: {pval}")
            if len(highlights) >= 3:
                break

    return " | ".join(highlights) if highlights else None


def parse_digikey_product(payload: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Extract normalized part number, pricing, stock, datasheet, and pinout from v4 response."""
    products = payload.get("Products")
    if not isinstance(products, list) or not products:
        return None

    prod = products[0]
    if not isinstance(prod, dict):
        return None

    variations = prod.get("ProductVariations")
    first_var = variations[0] if isinstance(variations, list) and variations else {}
    if not isinstance(first_var, dict):
        first_var = {}

    dk_pn = (
        first_var.get("DigiKeyProductNumber")
        or prod.get("DigiKeyPartNumber")
        or None
    )
    mfr_pn = prod.get("ManufacturerProductNumber") or prod.get("ManufacturerPartNumber")

    unit_price = prod.get("UnitPrice")
    if unit_price is None:
        pricing = first_var.get("StandardPricing")
        if isinstance(pricing, list) and pricing and isinstance(pricing[0], dict):
            unit_price = pricing[0].get("UnitPrice")

    stock = prod.get("QuantityAvailable")
    if stock is None:
        stock = first_var.get("QuantityAvailableforPackageType")

    return {
        "digikey_part_number": str(dk_pn) if dk_pn else None,
        "manufacturer_part_number": str(mfr_pn) if mfr_pn else None,
        "unit_price_usd": float(unit_price) if unit_price is not None else None,
        "stock_available": int(stock) if stock is not None else None,
        "product_url": prod.get("ProductUrl"),
        "datasheet_url": prod.get("DatasheetUrl"),
        "pinout_summary": extract_pinout_summary(prod),
    }


class DigiKeyService:
    """OAuth2 client-credentials integration for DigiKey Product Information v4."""

    def __init__(
        self,
        client_factory: Optional[Callable[[], httpx.Client]] = None,
    ) -> None:
        self._client_factory = client_factory or (
            lambda: httpx.Client(timeout=15.0)
        )
        self._cached_token: Optional[str] = None
        self._token_expires_at: float = 0.0

    @staticmethod
    def get_credentials() -> tuple[str, str]:
        client_id = (os.getenv("DIGIKEY_CLIENT_ID") or "").strip()
        client_secret = (os.getenv("DIGIKEY_CLIENT_SECRET") or "").strip()
        return client_id, client_secret

    @staticmethod
    def is_sandbox() -> bool:
        return (os.getenv("DIGIKEY_USE_SANDBOX") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )

    def get_base_url(self) -> str:
        return DIGIKEY_SANDBOX_BASE if self.is_sandbox() else DIGIKEY_PROD_BASE

    def is_configured(self) -> bool:
        cid, csec = self.get_credentials()
        return bool(cid and csec)

    def _get_access_token(self, client: httpx.Client) -> str:
        client_id, client_secret = self.get_credentials()
        if not client_id or not client_secret:
            raise DigiKeyConfigurationError(
                "DIGIKEY_CLIENT_ID and DIGIKEY_CLIENT_SECRET must be set in .env."
            )

        now = time.time()
        if self._cached_token and now < self._token_expires_at - 30:
            return self._cached_token

        token_url = f"{self.get_base_url()}/v1/oauth2/token"
        try:
            resp = client.post(
                token_url,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "client_credentials",
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if resp.status_code == 429:
                raise DigiKeyRateLimitError("DigiKey OAuth2 rate limit exceeded.")
            if resp.status_code in (401, 403):
                raise DigiKeyConfigurationError(
                    f"DigiKey rejected Client ID / Secret (HTTP {resp.status_code})."
                )
            resp.raise_for_status()
            body = resp.json()
        except DigiKeyServiceError:
            raise
        except httpx.TimeoutException as exc:
            raise DigiKeyNetworkError(f"DigiKey OAuth2 timeout: {exc}") from exc
        except Exception as exc:
            raise DigiKeyNetworkError(f"DigiKey OAuth2 request failed: {exc}") from exc

        token = body.get("access_token")
        if not token:
            raise DigiKeyServiceError("DigiKey OAuth2 response missing access_token.")

        expires_in = int(body.get("expires_in") or 599)
        self._cached_token = str(token)
        self._token_expires_at = now + expires_in
        return self._cached_token

    def search_part(self, keyword: str) -> Optional[dict[str, Any]]:
        """Search DigiKey v4 Keyword endpoint and return normalized component metadata."""
        client_id, client_secret = self.get_credentials()
        if not client_id or not client_secret:
            raise DigiKeyConfigurationError(
                "DIGIKEY_CLIENT_ID and DIGIKEY_CLIENT_SECRET are not configured in .env."
            )

        with self._client_factory() as client:
            token = self._get_access_token(client)
            search_url = f"{self.get_base_url()}/products/v4/search/keyword"
            try:
                resp = client.post(
                    search_url,
                    json={"Keywords": keyword, "RecordCount": 3},
                    headers={
                        "Authorization": f"Bearer {token}",
                        "X-DIGIKEY-Client-Id": client_id,
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                )
                if resp.status_code == 429:
                    raise DigiKeyRateLimitError("DigiKey search rate limit exceeded.")
                if resp.status_code in (401, 403):
                    # Invalidate cached token in case it expired early
                    self._cached_token = None
                    raise DigiKeyConfigurationError(
                        f"DigiKey API authorization failed (HTTP {resp.status_code})."
                    )
                resp.raise_for_status()
                return parse_digikey_product(resp.json())
            except DigiKeyServiceError:
                raise
            except httpx.TimeoutException as exc:
                raise DigiKeyNetworkError(f"DigiKey search timeout: {exc}") from exc
            except Exception as exc:
                raise DigiKeyNetworkError(f"DigiKey search failed: {exc}") from exc
