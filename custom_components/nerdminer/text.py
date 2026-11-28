"""Text entities for the miner config: payout wallet, pool host, pool password."""

from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NerdMinerConfigEntry
from .entity import MinerConfigEntity

TEXTS = {  # key -> (config key, regex, password mode)
    "wallet": ("wallet", r"^(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,89}$", False),
    "pool_url": ("pool_url", r"^[A-Za-z0-9.\-]{3,63}$", False),
    "pool_password": ("pool_password", r"^.{0,79}$", True),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    if miner := entry.runtime_data.miner:
        async_add_entities(MinerText(miner, entry, key) for key in TEXTS)


class MinerText(MinerConfigEntity, TextEntity):
    _attr_native_max = 79

    def __init__(self, coordinator, entry, key: str) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator, entry, key)
        self._cfg_key, self._attr_pattern, secret = TEXTS[key]
        self._attr_mode = TextMode.PASSWORD if secret else TextMode.TEXT

    @property
    def native_value(self) -> str | None:
        value = self._config().get(self._cfg_key)
        return None if value is None else str(value)

    async def async_set_value(self, value: str) -> None:
        await self._write(self._cfg_key, value.strip())
