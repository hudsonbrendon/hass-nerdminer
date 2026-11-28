"""Firmware update for the miner from the LocalAPI fork releases (OTA over WiFi)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NerdMinerApiError
from .const import FIRMWARE_ASSET, FIRMWARE_REPO
from .coordinator import NerdMinerConfigEntry
from .entity import NerdMinerEntity

SCAN_INTERVAL = timedelta(hours=6)
RELEASES = f"https://api.github.com/repos/{FIRMWARE_REPO}/releases/latest"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if miner := entry.runtime_data.miner:
        async_add_entities([FirmwareUpdate(miner, entry, "firmware")], update_before_add=True)


def _bare(version: str | None) -> str | None:
    return version.lstrip("vV") if version else None


class FirmwareUpdate(NerdMinerEntity, UpdateEntity):
    _attr_supported_features = UpdateEntityFeature.INSTALL
    _attr_should_poll = True
    _attr_title = "NerdMiner LocalAPI"
    _asset_url: str | None = None

    @property
    def installed_version(self) -> str | None:
        return _bare(self.data.get("version"))

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        return latest_version != installed_version

    async def async_update(self) -> None:
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(RELEASES, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status != 200:
                    return
                release: dict[str, Any] = await resp.json()
        except (aiohttp.ClientError, TimeoutError):
            return
        asset = next((a for a in release.get("assets", []) if a["name"] == FIRMWARE_ASSET), None)
        if asset:
            self._attr_latest_version = _bare(release.get("tag_name"))
            self._attr_release_url = release.get("html_url")
            self._attr_release_summary = (release.get("body") or "")[:255] or None
            self._asset_url = asset["browser_download_url"]

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        if not self._asset_url:
            raise HomeAssistantError("No firmware asset found in the latest release")
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                self._asset_url, timeout=aiohttp.ClientTimeout(total=120)
            ) as resp:
                resp.raise_for_status()
                firmware = await resp.read()
            await self.coordinator.api.ota(firmware)  # type: ignore[attr-defined]
        except (aiohttp.ClientError, TimeoutError, NerdMinerApiError) as err:
            raise HomeAssistantError(f"Firmware update failed: {err}") from err
