"""Buttons for the miner: restart, next screen, factory reset of the config."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import MinerApi, NerdMinerApiError
from .coordinator import NerdMinerConfigEntry
from .entity import NerdMinerEntity


@dataclass(frozen=True, kw_only=True)
class MinerButtonDescription(ButtonEntityDescription):
    press_fn: Callable[[MinerApi], Awaitable[None]]


BUTTONS = (
    MinerButtonDescription(
        key="restart",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda api: api.restart(),
    ),
    MinerButtonDescription(
        key="next_screen",
        press_fn=lambda api: api.display(next_screen=True),
    ),
    MinerButtonDescription(
        # Wipes WiFi + config: the miner reboots into the NerdMinerAP portal.
        key="reset_config",
        entity_category=EntityCategory.CONFIG,
        press_fn=lambda api: api.reset(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if miner := entry.runtime_data.miner:
        async_add_entities(MinerButton(miner, entry, d) for d in BUTTONS)


class MinerButton(NerdMinerEntity, ButtonEntity):
    entity_description: MinerButtonDescription

    def __init__(self, coordinator, entry, description: MinerButtonDescription) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description

    async def async_press(self) -> None:
        try:
            await self.entity_description.press_fn(self.coordinator.api)
        except NerdMinerApiError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
