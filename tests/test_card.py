from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.dwarf.card import CARD_URL, OLD_LOCAL_CARD_URL, URL_BASE, async_remove_card, async_setup_card


async def _resources(hass: HomeAssistant):
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "lovelace", {})
    resources = hass.data["lovelace"].resources
    if not resources.loaded:
        await resources.async_load()
        resources.loaded = True
    return resources


def _ours(resources):
    return [r for r in resources.async_items() if r["url"].split("?")[0] in (CARD_URL, OLD_LOCAL_CARD_URL)]


async def test_card_is_added_once(hass: HomeAssistant):
    resources = await _resources(hass)
    await async_setup_card(hass)
    await async_setup_card(hass)
    ours = _ours(resources)
    assert len(ours) == 1
    assert ours[0]["type"] == "module"
    assert "?v=" in ours[0]["url"]


async def test_old_version_is_replaced_and_duplicates_removed(hass: HomeAssistant):
    resources = await _resources(hass)
    await resources.async_create_item({"res_type": "module", "url": f"{CARD_URL}?v=old"})
    await resources.async_create_item({"res_type": "module", "url": f"{CARD_URL}?v=older"})
    await resources.async_create_item({"res_type": "module", "url": "/local/other-card.js"})
    await async_setup_card(hass)
    ours = _ours(resources)
    assert len(ours) == 1
    assert not ours[0]["url"].endswith("v=old")
    assert any(r["url"] == "/local/other-card.js" for r in resources.async_items())


async def test_card_is_removed(hass: HomeAssistant):
    resources = await _resources(hass)
    await async_setup_card(hass)
    await async_remove_card(hass)
    assert _ours(resources) == []


def test_card_fonts_ship_with_the_card():
    from custom_components.dwarf.card import FRONTEND_DIR

    for weight in (400, 500, 600, 700):
        assert (FRONTEND_DIR / "fonts" / f"barlow-{weight}.woff2").stat().st_size > 1000
    assert (FRONTEND_DIR / "fonts" / "OFL.txt").exists()


async def test_card_is_served_by_the_integration_and_never_copied_to_www(hass: HomeAssistant, hass_client):
    www = Path(hass.config.path("www"))
    had_www = www.exists()
    resources = await _resources(hass)
    await async_setup_card(hass)
    url = _ours(resources)[0]["url"]
    assert url.startswith(f"{CARD_URL}?v=")
    client = await hass_client()
    assert (await client.get(url)).status == 200
    assert (await client.get(f"{URL_BASE}/fonts/barlow-500.woff2")).status == 200
    assert www.exists() == had_www and not (www / "dwarf").exists()


@pytest.mark.parametrize(
    "old", [OLD_LOCAL_CARD_URL, "/local/dwarf3/dwarf3-card.js", "/dwarf3_frontend/dwarf3-card.js"]
)
async def test_a_resource_from_an_older_version_is_moved(hass: HomeAssistant, old: str):
    resources = await _resources(hass)
    await resources.async_create_item({"res_type": "module", "url": f"{old}?v=abc"})
    await async_setup_card(hass)
    urls = [r["url"] for r in resources.async_items()]
    assert len(urls) == 1 and urls[0].startswith(f"{CARD_URL}?v=")
