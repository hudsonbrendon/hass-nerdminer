"""NerdMiner: pool account, Bitcoin network and (LocalAPI firmware) the miner itself."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import MinerApi, NetworkApi, PoolApi, pool_api_url
from .const import (
    CONF_BTC_ADDRESS,
    CONF_HOST,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import (
    MinerCoordinator,
    NerdMinerConfigEntry,
    NerdMinerRuntimeData,
    NetworkCoordinator,
    PoolCoordinator,
)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.UPDATE,
]


async def async_setup_entry(hass: HomeAssistant, entry: NerdMinerConfigEntry) -> bool:
    """Set up NerdMiner from a config entry."""
    session = async_get_clientsession(hass)

    miner = None
    pool_base = pool_api_url(None, None)
    if host := entry.data.get(CONF_HOST):
        miner = MinerCoordinator(hass, entry, MinerApi(session, host))
        # The miner may be off; pool/network entities still work and miner ones go unavailable.
        await miner.async_refresh()
        if miner.data:
            cfg = miner.data.get("config", {})
            pool_base = pool_api_url(cfg.get("pool_url"), cfg.get("pool_port"))

    pool = PoolCoordinator(
        hass,
        entry,
        PoolApi(session, pool_base),
        entry.data[CONF_BTC_ADDRESS],
        entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
    )
    network = NetworkCoordinator(hass, entry, NetworkApi(session))
    await pool.async_config_entry_first_refresh()
    await network.async_refresh()  # informative only; never blocks setup

    entry.runtime_data = NerdMinerRuntimeData(pool=pool, network=network, miner=miner)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NerdMinerConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: NerdMinerConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: NerdMinerConfigEntry, device: DeviceEntry
) -> bool:
    """Allow removing devices left behind by an old payout address or miner."""
    current = {entry.data[CONF_BTC_ADDRESS], f"{entry.entry_id}_network"}
    if mac := entry.data.get(CONF_MAC):
        current.add(mac)
    return not any(d == DOMAIN and ident in current for d, ident in device.identifiers)
