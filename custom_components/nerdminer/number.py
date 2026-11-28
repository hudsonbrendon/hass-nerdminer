"""Number entities for the miner config: pool port and UTC offset of the clock screen."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NerdMinerConfigEntry
from .entity import MinerConfigEntity

NUMBERS = {"pool_port": (1, 65535, None), "timezone": (-12, 14, "h")}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if miner := entry.runtime_data.miner:
        async_add_entities(MinerNumber(miner, entry, key) for key in NUMBERS)


class MinerNumber(MinerConfigEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    def __init__(self, coordinator, entry, key: str) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator, entry, key)
        self._attr_native_min_value, self._attr_native_max_value, unit = NUMBERS[key]
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self) -> float | None:
        return self._config().get(self._attr_translation_key)

    async def async_set_native_value(self, value: float) -> None:
        await self._write(self._attr_translation_key, int(value))
