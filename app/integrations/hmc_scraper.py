"""
Live HMC Makerspace (make.hmc.edu) & Machine Shop (sites.google.com) scraper.

CRITICAL: All network fetches run strictly on explicit user trigger
(POST /api/integrations/hmc/sync). Never runs on page load or import.
"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Callable, Optional

import httpx
from sqlmodel import Session, select

from app.models.domain import InventoryItem, MachineEquipment
from app.models.enums import FacilityEnum

MAKERSPACE_BASE_URL = "https://make.hmc.edu"
MAKERSPACE_CERTS_URL = f"{MAKERSPACE_BASE_URL}/api/v3/certification"
MAKERSPACE_INVENTORY_URL = f"{MAKERSPACE_BASE_URL}/api/v3/inventory"
MAKERSPACE_MACHINES_URL = f"{MAKERSPACE_BASE_URL}/api/v3/machine/"

MACHINE_SHOP_BASE_URL = "https://sites.google.com/g.hmc.edu/hmc-machine-shop"
MACHINE_SHOP_METAL_URL = f"{MACHINE_SHOP_BASE_URL}/machines/main-shop"
MACHINE_SHOP_WOOD_URL = f"{MACHINE_SHOP_BASE_URL}/machines/wood-shop"

_IGNORED_HEADINGS = {
    "metal shop",
    "wood shop",
    "machines",
    "hmc machine shop",
    "home",
    "tutorials",
    "safety",
    "courses",
    "resources",
    "team / faq",
}

_MAKERSPACE_SAFETY_ONLY = {
    "general safety",
    "3d printer safety",
    "laser cutter safety",
    "welding safety",
    "loom safety",
    "studio safety",
    "spray paint booth safety",
    "composite room safety",
    "wazer waterjet safety",
    "electronics safety",
    "protomax waterjet safety",
}


class _HeadingExtractor(HTMLParser):
    """Lightweight stdlib HTML parser that extracts h1/h2/h3 text blocks."""

    def __init__(self) -> None:
        super().__init__()
        self._in_heading = False
        self._skip_depth = 0
        self._buf: list[str] = []
        self.headings: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style"):
            self._skip_depth += 1
        elif self._skip_depth == 0 and tag_l in ("h1", "h2", "h3"):
            self._in_heading = True
            self._buf = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag_l in ("h1", "h2", "h3") and self._in_heading:
            raw = html.unescape("".join(self._buf)).strip()
            if raw:
                self.headings.append(raw)
            self._in_heading = False
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_heading and self._skip_depth == 0:
            self._buf.append(data)


def parse_google_sites_machines(html_text: str) -> list[str]:
    """Extract individual machine names from an HMC Machine Shop Google Sites page."""
    parser = _HeadingExtractor()
    parser.feed(html_text)

    machines: list[str] = []
    seen: set[str] = set()
    for heading in parser.headings:
        # Google Sites rows often combine two side-by-side columns with tabs or >=2 spaces
        parts = re.split(r"\t+|\s{2,}", heading)
        for part in parts:
            name = re.sub(r"\s+", " ", part).strip(" \t\r\n•-")
            if not name or len(name) < 2:
                continue
            key = name.lower()
            if key in _IGNORED_HEADINGS or key in seen:
                continue
            seen.add(key)
            machines.append(name)
    return machines


def parse_makerspace_certifications(
    certs_payload: Any,
) -> list[dict[str, Optional[str]]]:
    """Normalize public make.hmc.edu /api/v3/certification JSON into machine/tool records."""
    if not isinstance(certs_payload, list):
        return []

    records: list[dict[str, Optional[str]]] = []
    seen: set[str] = set()
    for entry in certs_payload:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        key = name.lower()
        if key in _MAKERSPACE_SAFETY_ONLY or key in seen:
            continue
        seen.add(key)

        desc_raw = str(entry.get("description") or "").strip()
        desc_short = re.sub(r"\s+", " ", desc_raw)[:280] if desc_raw else None
        records.append(
            {
                "name": name,
                "required_cert": f"{name} (Makerspace Cert)",
                "description": desc_short,
            }
        )
    return records


class HMCScraperService:
    """Fetches live HMC Makerspace and Machine Shop equipment/inventory into Postgres."""

    def __init__(
        self,
        client_factory: Optional[Callable[[], httpx.Client]] = None,
    ) -> None:
        self._client_factory = client_factory or (
            lambda: httpx.Client(
                timeout=15.0,
                follow_redirects=True,
                headers={"User-Agent": "Wally-HMC-E190-Scraper/1.0"},
            )
        )

    def _upsert_equipment(
        self,
        session: Session,
        *,
        name: str,
        facility: FacilityEnum,
        source_url: str,
        status: str = "operational",
        required_cert: Optional[str] = None,
        description: Optional[str] = None,
    ) -> MachineEquipment:
        existing = session.exec(
            select(MachineEquipment).where(
                MachineEquipment.name == name,
                MachineEquipment.facility == facility,
            )
        ).first()
        now = datetime.now(timezone.utc)
        if existing:
            existing.status = status
            existing.source_url = source_url
            existing.last_synced_at = now
            if required_cert is not None:
                existing.required_cert = required_cert
            if description is not None:
                existing.description = description
            session.add(existing)
            return existing

        item = MachineEquipment(
            name=name,
            facility=facility,
            status=status,
            required_cert=required_cert,
            description=description,
            source_url=source_url,
            last_synced_at=now,
        )
        session.add(item)
        return item

    def _upsert_inventory(
        self,
        session: Session,
        *,
        sku: str,
        name: str,
        category: str,
        facility: FacilityEnum,
        location: str,
        quantity: int,
        unit: str = "pcs",
    ) -> InventoryItem:
        existing = session.exec(
            select(InventoryItem).where(InventoryItem.sku == sku)
        ).first()
        now = datetime.now(timezone.utc)
        if existing:
            existing.name = name
            existing.category = category
            existing.facility = facility
            existing.location = location
            existing.quantity = max(0, quantity)
            existing.unit = unit
            existing.updated_at = now
            session.add(existing)
            return existing

        inv = InventoryItem(
            sku=sku,
            name=name,
            category=category,
            facility=facility,
            location=location,
            quantity=max(0, quantity),
            unit=unit,
            updated_at=now,
        )
        session.add(inv)
        return inv

    def sync_all(self, session: Session) -> dict[str, Any]:
        """Fetch live data from make.hmc.edu and hmc-machine-shop and persist to DB."""
        sources: list[dict[str, Any]] = []
        warnings: list[str] = []
        synced_equipment = 0
        synced_inventory = 0

        makerspace_headers: dict[str, str] = {"Accept": "application/json"}
        cookie = (os.getenv("HMC_MAKERSPACE_COOKIE") or "").strip()
        token = (os.getenv("HMC_MAKERSPACE_TOKEN") or "").strip()
        if cookie:
            makerspace_headers["Cookie"] = cookie
        if token:
            makerspace_headers["Authorization"] = f"Bearer {token}"

        with self._client_factory() as client:
            # 1. HMC Makerspace public certifications/tools JSON
            try:
                resp = client.get(MAKERSPACE_CERTS_URL, headers=makerspace_headers)
                resp.raise_for_status()
                certs = parse_makerspace_certifications(resp.json())
                for rec in certs:
                    self._upsert_equipment(
                        session,
                        name=rec["name"] or "",
                        facility=FacilityEnum.MAKERSPACE,
                        source_url=MAKERSPACE_BASE_URL,
                        required_cert=rec["required_cert"],
                        description=rec["description"],
                    )
                synced_equipment += len(certs)
                sources.append(
                    {
                        "source": "HMC Makerspace Certifications/Tools",
                        "url": MAKERSPACE_CERTS_URL,
                        "status": "ok",
                        "items_found": len(certs),
                    }
                )
            except Exception as exc:
                msg = f"Makerspace certifications sync failed: {exc}"
                warnings.append(msg)
                sources.append(
                    {
                        "source": "HMC Makerspace Certifications/Tools",
                        "url": MAKERSPACE_CERTS_URL,
                        "status": "error",
                        "items_found": 0,
                        "note": msg,
                    }
                )

            # 2. HMC Makerspace live inventory API (requires HMC SSO unless cookie/token provided)
            try:
                inv_resp = client.get(
                    MAKERSPACE_INVENTORY_URL, headers=makerspace_headers
                )
                if inv_resp.status_code in (401, 403):
                    note = (
                        "make.hmc.edu /api/v3/inventory requires HMC SSO login "
                        f"(HTTP {inv_resp.status_code}); public Makerspace tool certifications synced instead."
                    )
                    warnings.append(note)
                    sources.append(
                        {
                            "source": "HMC Makerspace Stockroom Inventory",
                            "url": MAKERSPACE_INVENTORY_URL,
                            "status": "auth_required",
                            "items_found": 0,
                            "note": note,
                        }
                    )
                else:
                    inv_resp.raise_for_status()
                    inv_data = inv_resp.json()
                    inv_rows = inv_data if isinstance(inv_data, list) else []
                    for idx, row in enumerate(inv_rows):
                        if not isinstance(row, dict):
                            continue
                        item_name = str(row.get("name") or "").strip()
                        if not item_name:
                            continue
                        sku = str(row.get("sku") or row.get("uuid") or f"MK-SYNC-{idx+1}")[:64]
                        qty = int(row.get("quantity") or row.get("stock") or 0)
                        loc = str(row.get("location") or row.get("bin") or "Makerspace")[:120]
                        cat = str(row.get("category") or "Makerspace Stock")[:80]
                        self._upsert_inventory(
                            session,
                            sku=sku,
                            name=item_name[:200],
                            category=cat,
                            facility=FacilityEnum.MAKERSPACE,
                            location=loc,
                            quantity=qty,
                            unit=str(row.get("unit") or "pcs")[:32],
                        )
                        synced_inventory += 1
                    sources.append(
                        {
                            "source": "HMC Makerspace Stockroom Inventory",
                            "url": MAKERSPACE_INVENTORY_URL,
                            "status": "ok",
                            "items_found": synced_inventory,
                        }
                    )
            except Exception as exc:
                note = f"Makerspace inventory sync skipped: {exc}"
                warnings.append(note)
                sources.append(
                    {
                        "source": "HMC Makerspace Stockroom Inventory",
                        "url": MAKERSPACE_INVENTORY_URL,
                        "status": "error",
                        "items_found": 0,
                        "note": note,
                    }
                )

            # 3. HMC Machine Shop (Metal Shop & Wood Shop)
            for label, url, facility, cert in [
                (
                    "HMC Machine Shop (Main Metal Shop)",
                    MACHINE_SHOP_METAL_URL,
                    FacilityEnum.MACHINE_SHOP,
                    "HMC Machine Shop Safety Orientation",
                ),
                (
                    "HMC Machine Shop (Wood Shop)",
                    MACHINE_SHOP_WOOD_URL,
                    FacilityEnum.WOOD_SHOP,
                    "HMC Wood Shop Safety Checkoff",
                ),
            ]:
                try:
                    page_resp = client.get(url)
                    page_resp.raise_for_status()
                    machine_names = parse_google_sites_machines(page_resp.text)
                    for m_name in machine_names:
                        self._upsert_equipment(
                            session,
                            name=m_name,
                            facility=facility,
                            source_url=url,
                            required_cert=cert,
                        )
                    synced_equipment += len(machine_names)
                    sources.append(
                        {
                            "source": label,
                            "url": url,
                            "status": "ok",
                            "items_found": len(machine_names),
                        }
                    )
                except Exception as exc:
                    note = f"{label} sync failed: {exc}"
                    warnings.append(note)
                    sources.append(
                        {
                            "source": label,
                            "url": url,
                            "status": "error",
                            "items_found": 0,
                            "note": note,
                        }
                    )

        session.commit()
        all_equipment = session.exec(
            select(MachineEquipment).order_by(
                MachineEquipment.facility, MachineEquipment.name
            )
        ).all()

        return {
            "synced_equipment_count": synced_equipment,
            "synced_inventory_count": synced_inventory,
            "sources": sources,
            "warnings": warnings,
            "equipment": all_equipment,
        }


def build_live_shop_context(session: Session) -> str:
    """Summarize synced live HMC equipment & campus stockroom items for Gemini prompts."""
    equipment = session.exec(
        select(MachineEquipment).order_by(
            MachineEquipment.facility, MachineEquipment.name
        )
    ).all()
    inventory = session.exec(
        select(InventoryItem).where(InventoryItem.quantity > 0).limit(30)
    ).all()

    if not equipment and not inventory:
        return ""

    parts: list[str] = ["## Live HMC Campus Shop Capabilities & Stock"]
    if equipment:
        by_facility: dict[str, list[str]] = {}
        for eq in equipment:
            fac = eq.facility.value if hasattr(eq.facility, "value") else str(eq.facility)
            by_facility.setdefault(fac, []).append(eq.name)
        for fac, names in by_facility.items():
            parts.append(f"- {fac.upper()} machines/tools: {', '.join(names[:25])}")

    if inventory:
        stock_strs = [
            f"{it.name} ({it.quantity} {it.unit} @ {it.location})"
            for it in inventory[:20]
        ]
        parts.append(f"- In-stock campus items: {'; '.join(stock_strs)}")

    return "\n".join(parts)
