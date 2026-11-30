"""HTTP clients: Public-Pool, mempool.space/CoinGecko and the miner's local API."""

from __future__ import annotations

from typing import Any

import aiohttp

from .const import COINGECKO_PRICE, MEMPOOL_API, PUBLIC_POOL_API

TIMEOUT = aiohttp.ClientTimeout(total=15)


class NerdMinerApiError(Exception):
    """Raised on API failures."""


async def _request(session: aiohttp.ClientSession, method: str, url: str, **kwargs: Any) -> Any:
    try:
        async with session.request(method, url, timeout=TIMEOUT, **kwargs) as resp:
            if resp.status != 200:
                raise NerdMinerApiError(f"HTTP {resp.status} from {url}")
            return await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise NerdMinerApiError(f"{url}: {str(err) or type(err).__name__}") from err


def pool_api_url(pool_url: str | None, pool_port: int | None) -> str:
    """Public-Pool compatible API base for the pool the miner points at (mirrors the firmware)."""
    known = {
        "pool.sethforprivacy.com": "https://pool.sethforprivacy.com/api",
        "pool.solomining.de": "https://pool.solomining.de/api",
    }
    if pool_url in known:
        return known[pool_url]
    if pool_url and pool_port == 2018:  # self-hosted public-pool (Umbrel/Start9)
        return f"http://{pool_url}:2019/api"
    return PUBLIC_POOL_API


class PoolApi:
    """Public-Pool REST API (per address stats)."""

    def __init__(self, session: aiohttp.ClientSession, base: str = PUBLIC_POOL_API) -> None:
        self._session = session
        self.base = base

    async def client(self, address: str) -> dict[str, Any]:
        return await _request(self._session, "GET", f"{self.base}/client/{address}")


class NetworkApi:
    """mempool.space + CoinGecko, the same sources the NerdMiner screen uses."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def fetch(self, currency: str) -> dict[str, Any]:
        cur = currency.lower()
        height = await _request(self._session, "GET", f"{MEMPOOL_API}/blocks/tip/height")
        adjustment = await _request(self._session, "GET", f"{MEMPOOL_API}/v1/difficulty-adjustment")
        fees = await _request(self._session, "GET", f"{MEMPOOL_API}/v1/fees/recommended")
        hashrate = await _request(self._session, "GET", f"{MEMPOOL_API}/v1/mining/hashrate/3d")
        try:  # CoinGecko rate-limits anonymous clients now and then; keep the rest
            price = await _request(
                self._session,
                "GET",
                COINGECKO_PRICE,
                params={"ids": "bitcoin", "vs_currencies": cur},
            )
        except NerdMinerApiError:
            price = {}
        return {
            "height": int(height),
            "adjustment": adjustment,
            "fees": fees,
            "network_hashrate": hashrate.get("currentHashrate"),
            "difficulty": hashrate.get("currentDifficulty"),
            "price": price.get("bitcoin", {}).get(cur),
            "currency": currency.upper(),
        }


class MinerApi:
    """Local API of the NerdMiner LocalAPI firmware (hudsonbrendon/NerdMiner_v2)."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        self._session = session
        self.host = host
        self._base = f"http://{host}"

    async def info(self) -> dict[str, Any]:
        return await _request(self._session, "GET", f"{self._base}/api/system/info")

    async def set_config(self, **values: Any) -> None:
        """Saves config on the miner; it restarts afterwards."""
        await _request(self._session, "PATCH", f"{self._base}/api/system", json=values)

    async def restart(self) -> None:
        await _request(self._session, "POST", f"{self._base}/api/system/restart")

    async def reset(self) -> None:
        await _request(self._session, "POST", f"{self._base}/api/system/reset")

    async def display(self, **values: Any) -> None:
        await _request(self._session, "POST", f"{self._base}/api/display", json=values)

    async def ota(self, firmware: bytes) -> None:
        form = aiohttp.FormData()
        form.add_field("firmware", firmware, filename="firmware.bin")
        try:
            async with self._session.post(
                f"{self._base}/api/system/OTA", data=form, timeout=aiohttp.ClientTimeout(total=300)
            ) as resp:
                if resp.status != 200:
                    raise NerdMinerApiError(f"OTA failed: HTTP {resp.status}")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise NerdMinerApiError(f"OTA failed: {err}") from err
