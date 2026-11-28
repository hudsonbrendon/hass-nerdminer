"""Switches for the miner: screen backlight and saving stats to flash."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NerdMinerApiError
from .coordinator import NerdMinerConfigEntry
from .entity import MinerConfigEntity, NerdMinerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if miner := entry.runtime_data.miner:
        async_add_entities(
            [DisplaySwitch(miner, entry, "display"), SaveStatsSwitch(miner, entry, "save_stats")]
        )


class DisplaySwitch(NerdMinerEntity, SwitchEntity):
    """Screen backlight (does not restart the miner)."""

    @property
    def is_on(self) -> bool | None:
        return self.data.get("display_on")

    async def _set(self, on: bool) -> None:
        try:
            await self.coordinator.api.display(on=on)  # type: ignore[attr-defined]
        except NerdMinerApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)


class SaveStatsSwitch(MinerConfigEntity, SwitchEntity):
    """Persist best difficulty/shares across reboots (firmware 'save stats to NVS')."""

    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool | None:
        return self._config().get("save_stats")

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._write("save_stats", True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._write("save_stats", False)
