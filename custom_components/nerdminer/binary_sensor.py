"""Binary sensors: address online on the pool, miner connected to the pool."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import NerdMinerConfigEntry
from .entity import NerdMinerEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    rt = entry.runtime_data
    entities: list[BinarySensorEntity] = [PoolOnline(rt.pool, entry, "online")]
    if rt.miner:
        entities.append(MinerPoolConnected(rt.miner, entry, "pool_connected"))
    async_add_entities(entities)


class PoolOnline(NerdMinerEntity, BinarySensorEntity):
    """On while at least one worker of the address is reporting to the pool."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self) -> bool:
        return bool(self.data.get("workersCount"))


class MinerPoolConnected(NerdMinerEntity, BinarySensorEntity):
    """On while the miner holds a subscribed stratum session."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self) -> bool:
        return bool(self.data.get("pool_connected") and self.data.get("pool_subscribed"))
