"""The dashboard card: served by the integration and added to the dashboard resources, so the card picker lists it.

The resource URL carries a hash of the file, so browsers fetch the card again after every update.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

URL_BASE = "/dwarf_frontend"
CARD_FILE = "dwarf-card.js"
CARD_URL = f"{URL_BASE}/{CARD_FILE}"
FRONTEND_DIR = Path(__file__).parent / "frontend"

# Up to 0.9.0 the card was copied into config/www and loaded from /local.
OLD_LOCAL_CARD_URL = f"/local/dwarf/{CARD_FILE}"
# Before 0.9 this integration was called dwarf3. Its card lived at these addresses, and a dashboard that
# still lists one gets pointed at the new card instead of keeping a dead resource.
LEGACY_CARD_URLS = ("/dwarf3_frontend/dwarf3-card.js", "/local/dwarf3/dwarf3-card.js")


def _is_ours(url: str) -> bool:
    return str(url).split("?")[0] in (CARD_URL, OLD_LOCAL_CARD_URL, *LEGACY_CARD_URLS)


def _version() -> str:
    return hashlib.sha256((FRONTEND_DIR / CARD_FILE).read_bytes()).hexdigest()[:10]


def _resources(hass: HomeAssistant):
    """The storage-mode resource collection, or None when resources are in YAML or the dashboards are not loaded."""
    lovelace = hass.data.get("lovelace")
    if lovelace is None:
        return None
    mode = getattr(lovelace, "resource_mode", None) or getattr(lovelace, "mode", None)
    return lovelace.resources if mode == "storage" else None


async def _loaded(resources) -> None:
    if not resources.loaded:
        await resources.async_load()
        resources.loaded = True


async def async_setup_card(hass: HomeAssistant) -> None:
    """Add the card to the dashboards. Entries of a domain set up together, so this runs one at a time."""
    lock = hass.data.setdefault(DOMAIN, {}).setdefault("card_lock", asyncio.Lock())
    async with lock:
        await _setup_card(hass)


async def async_register_card_path(hass: HomeAssistant) -> None:
    """Serve the bundled frontend folder. Done as early as possible, so a dashboard opened during startup finds it."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get("card_path"):
        await hass.http.async_register_static_paths([StaticPathConfig(URL_BASE, str(FRONTEND_DIR), True)])
        domain_data["card_path"] = True


async def _setup_card(hass: HomeAssistant) -> None:
    """A failure here is logged and never stops the integration."""
    try:
        await async_register_card_path(hass)
        url = f"{CARD_URL}?v={await hass.async_add_executor_job(_version)}"
        resources = _resources(hass)
        if resources is None:
            from homeassistant.components.frontend import add_extra_js_url

            add_extra_js_url(hass, url)
            hass.data[DOMAIN]["extra_js_url"] = url
            return
        await _loaded(resources)
        ours = [r for r in resources.async_items() if _is_ours(r["url"])]
        if not ours:
            await resources.async_create_item({"res_type": "module", "url": url})
            _LOGGER.debug("Added the DWARF 3 card to the dashboard resources")
            return
        first, *extra = ours
        if first["url"] != url:
            await resources.async_update_item(first["id"], {"res_type": "module", "url": url})
        for item in extra:
            await resources.async_delete_item(item["id"])
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Could not add the DWARF 3 card to the dashboards", exc_info=True)


async def async_remove_card(hass: HomeAssistant) -> None:
    """Take the card out of the dashboard resources, when the last DWARF 3 is removed."""
    try:
        if url := hass.data.get(DOMAIN, {}).pop("extra_js_url", None):
            from homeassistant.components.frontend import remove_extra_js_url

            remove_extra_js_url(hass, url)
        resources = _resources(hass)
        if resources is None:
            return
        await _loaded(resources)
        for item in list(resources.async_items()):
            if _is_ours(item["url"]):
                await resources.async_delete_item(item["id"])
    except Exception:  # noqa: BLE001
        _LOGGER.warning("Could not remove the DWARF 3 card from the dashboards", exc_info=True)
