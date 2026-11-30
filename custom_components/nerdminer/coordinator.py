"""Coordinators: pool account, Bitcoin network and the local miner."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MinerApi, NerdMinerApiError, NetworkApi, PoolApi
from .const import DOMAIN, MINER_SCAN_INTERVAL, NETWORK_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


class _Coordinator(DataUpdateCoordinator[dict[str, Any]]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, name: str, seconds: int) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{name}",
            update_interval=timedelta(seconds=seconds),
        )

    async def _fetch(self) -> dict[str, Any]:
        raise NotImplementedError

    # Public-Pool resets connections now and then and the miner's single-threaded web server
    # misses a poll while busy; ride out short hiccups instead of flapping to unavailable.
    MAX_SOFT_FAILURES = 3
    _soft_failures = 0

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self._fetch()
        except NerdMinerApiError as err:
            if self.data is not None and self._soft_failures < self.MAX_SOFT_FAILURES:
                self._soft_failures += 1
                self.logger.debug("%s: keeping last data after error: %s", self.name, err)
                return self.data
            raise UpdateFailed(str(err)) from err
        self._soft_failures = 0
        return data


class PoolCoordinator(_Coordinator):
    """Stats of the payout address on a Public-Pool compatible pool."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, api: PoolApi, address: str, seconds: int
    ) -> None:
        super().__init__(hass, entry, "pool", seconds)
        self.api = api
        self.address = address

    async def _fetch(self) -> dict[str, Any]:
        return await self.api.client(self.address)


class NetworkCoordinator(_Coordinator):
    """Block height, difficulty, network hashrate, fees and BTC price."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: NetworkApi) -> None:
        super().__init__(hass, entry, "network", NETWORK_SCAN_INTERVAL)
        self.api = api

    async def _fetch(self) -> dict[str, Any]:
        return await self.api.fetch(self.hass.config.currency)


class MinerCoordinator(_Coordinator):
    """Local API of the miner (LocalAPI firmware)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: MinerApi) -> None:
        super().__init__(hass, entry, "miner", MINER_SCAN_INTERVAL)
        self.api = api

    async def _fetch(self) -> dict[str, Any]:
        return await self.api.info()


@dataclass
class NerdMinerRuntimeData:
    pool: PoolCoordinator
    network: NetworkCoordinator
    miner: MinerCoordinator | None


type NerdMinerConfigEntry = ConfigEntry[NerdMinerRuntimeData]
