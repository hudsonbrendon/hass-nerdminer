"""Base entities and the three devices (miner, pool account, Bitcoin network)."""

from __future__ import annotations

from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceEntryType,
    DeviceInfo,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NerdMinerApiError
from .const import ATTRIBUTION, CONF_BTC_ADDRESS, CONF_MAC, DOMAIN
from .coordinator import (
    MinerCoordinator,
    NerdMinerConfigEntry,
    NetworkCoordinator,
    PoolCoordinator,
    _Coordinator,
)


class NerdMinerEntity(CoordinatorEntity[_Coordinator]):
    """Entity bound to one coordinator; `key` doubles as translation key."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: _Coordinator, entry: NerdMinerConfigEntry, key: str) -> None:
        super().__init__(coordinator)
        self.entry = entry
        self._attr_translation_key = key
        if isinstance(coordinator, MinerCoordinator):
            info = coordinator.data or {}
            # MAC saved by the config flow keeps ids stable even if the miner is off at startup.
            mac = entry.data.get(CONF_MAC) or info.get("mac") or entry.entry_id
            self._attr_unique_id = f"{mac}_{key}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, mac)},
                connections={(CONNECTION_NETWORK_MAC, mac)} if ":" in mac else set(),
                translation_key="miner",
                manufacturer="BitMaker / LilyGo",
                model=info.get("board", "NerdMiner"),
                sw_version=info.get("version"),
                hw_version=info.get("chip"),
                configuration_url=f"http://{coordinator.api.host}",
            )
        elif isinstance(coordinator, PoolCoordinator):
            self._attr_unique_id = f"{coordinator.address}_{key}"
            self._attr_attribution = ATTRIBUTION
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, coordinator.address)},
                translation_key="pool",
                manufacturer="Public-Pool",
                model="Solo mining account",
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=f"https://web.public-pool.io/#/app/{coordinator.address}",
            )
        else:
            assert isinstance(coordinator, NetworkCoordinator)
            self._attr_unique_id = f"{entry.entry_id}_network_{key}"
            self._attr_attribution = ATTRIBUTION
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}_network")},
                translation_key="network",
                manufacturer="mempool.space",
                model="Bitcoin",
                entry_type=DeviceEntryType.SERVICE,
            )

    @property
    def data(self) -> dict[str, Any]:
        return self.coordinator.data or {}


class MinerConfigEntity(NerdMinerEntity):
    """Writes one key of the miner config; the firmware saves it and restarts."""

    _attr_entity_category = EntityCategory.CONFIG

    def _config(self) -> dict[str, Any]:
        return self.data.get("config") or {}

    async def _write(self, key: str, value: Any) -> None:
        coordinator = self.coordinator
        assert isinstance(coordinator, MinerCoordinator)
        try:
            await coordinator.api.set_config(**{key: value})
        except NerdMinerApiError as err:
            raise HomeAssistantError(str(err)) from err
        if coordinator.data:  # optimistic until the miner is back
            coordinator.data.setdefault("config", {})[key] = value
            coordinator.async_set_updated_data(coordinator.data)
        if key == "wallet" and value != self.entry.data[CONF_BTC_ADDRESS]:
            # Pool stats follow the miner's payout address.
            self.hass.config_entries.async_update_entry(
                self.entry, data={**self.entry.data, CONF_BTC_ADDRESS: value}, unique_id=value
            )
