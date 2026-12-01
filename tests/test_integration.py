"""End-to-end tests against recorded API payloads (Public-Pool, mempool.space, miner local API)."""

import json
from pathlib import Path

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.nerdminer.const import (
    COINGECKO_PRICE,
    CONF_BTC_ADDRESS,
    CONF_HOST,
    CONF_MAC,
    DOMAIN,
    MEMPOOL_API,
    PUBLIC_POOL_API,
)

FIX = Path(__file__).parent / "fixtures"
POOL = json.loads((FIX / "pool_client.json").read_text())
NET = json.loads((FIX / "network.json").read_text())
MINER = json.loads((FIX / "miner_info.json").read_text())
ADDR = MINER["config"]["wallet"]
NEW_ADDR = "bc1qx5m90s3xp8as7lepghvq5885ccf8g6y6v8a0e7"
HOST = "192.168.31.50"
RELEASES = "https://api.github.com/repos/hudsonbrendon/NerdMiner_v2/releases/latest"


@pytest.fixture
def apis(aioclient_mock: AiohttpClientMocker) -> AiohttpClientMocker:
    for addr in (ADDR, NEW_ADDR):
        aioclient_mock.get(f"{PUBLIC_POOL_API}/client/{addr}", json=POOL)
    aioclient_mock.get(f"{MEMPOOL_API}/blocks/tip/height", text=str(NET["height"]))
    aioclient_mock.get(f"{MEMPOOL_API}/v1/difficulty-adjustment", json=NET["adjustment"])
    aioclient_mock.get(f"{MEMPOOL_API}/v1/fees/recommended", json=NET["fees"])
    aioclient_mock.get(f"{MEMPOOL_API}/v1/mining/hashrate/3d", json=NET["hashrate"])
    aioclient_mock.get(COINGECKO_PRICE, json={"bitcoin": {"usd": 60000}})
    aioclient_mock.get(f"http://{HOST}/api/system/info", json=MINER)
    aioclient_mock.patch(f"http://{HOST}/api/system", json={"ok": True})
    aioclient_mock.post(f"http://{HOST}/api/system/restart", json={"ok": True})
    aioclient_mock.get(RELEASES, status=404)
    return aioclient_mock


async def _setup(hass: HomeAssistant, data: dict) -> MockConfigEntry:
    hass.config.currency = "USD"
    entry = MockConfigEntry(domain=DOMAIN, data=data, unique_id=data[CONF_BTC_ADDRESS])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, unique_id: str, domain: str = "sensor") -> str:
    entity_id = er.async_get(hass).async_get_entity_id(domain, DOMAIN, unique_id)
    assert entity_id, unique_id
    return hass.states.get(entity_id).state


async def test_pool_and_network(hass: HomeAssistant, apis: AiohttpClientMocker) -> None:
    entry = await _setup(hass, {CONF_BTC_ADDRESS: ADDR})
    acc = POOL["accounting"]
    # Public-Pool reports H/s; the integration shows kH/s.
    hashrate = float(_state(hass, f"{ADDR}_hashrate"))
    assert hashrate == pytest.approx(acc["hashRateLast10Minutes"] / 1000)
    assert _state(hass, f"{ADDR}_accepted_shares") == str(acc["totalAcceptedShares"])
    assert _state(hass, f"{ADDR}_workers_count") == "1"
    assert _state(hass, f"{ADDR}_online", "binary_sensor") == "on"
    net = f"{entry.entry_id}_network_"
    assert _state(hass, net + "block_height") == str(NET["height"])
    assert _state(hass, net + "block_reward") == "3.125"
    assert _state(hass, net + "blocks_to_retarget") == str(NET["adjustment"]["remainingBlocks"])
    assert _state(hass, f"{ADDR}_block_candidates") == str(acc["blockCandidateCount"])
    assert _state(hass, net + "btc_price") == "60000.0"
    # Solo odds: hashrate * 86400 / (difficulty * 2^32) blocks per day.
    bpd = acc["hashRateLast10Minutes"] * 86400 / (NET["hashrate"]["currentDifficulty"] * 2**32)
    assert float(_state(hass, net + "block_odds_per_day")) == pytest.approx(1 / bpd, rel=1e-6)
    # No host -> no miner entities.
    reg = er.async_get(hass)
    assert not reg.async_get_entity_id("sensor", DOMAIN, "AA:BB:CC:DD:EE:FF_temperature")


async def test_miner_entities_and_wallet_change(
    hass: HomeAssistant, apis: AiohttpClientMocker
) -> None:
    mac = MINER["mac"]
    entry = await _setup(hass, {CONF_BTC_ADDRESS: ADDR, CONF_HOST: HOST, CONF_MAC: mac})
    assert _state(hass, f"{mac}_miner_hashrate") == "48.7"
    assert _state(hass, f"{mac}_temperature") == "41.5"
    assert _state(hass, f"{mac}_best_hash_difficulty") == "0.0142"
    assert _state(hass, f"{mac}_reset_reason") == "software"
    assert _state(hass, f"{mac}_screen") == "1"
    assert _state(hass, f"{mac}_candidates_16bit") == "1093"
    boot = _state(hass, f"{mac}_boot_time")
    coordinator = entry.runtime_data.miner
    coordinator.data = {**coordinator.data, "uptime_s": coordinator.data["uptime_s"] + 40}
    coordinator.async_update_listeners()  # same boot seen 40 s later must not move
    assert _state(hass, f"{mac}_boot_time") == boot
    assert _state(hass, f"{mac}_state") == "hashing"
    assert _state(hass, f"{mac}_pool_connected", "binary_sensor") == "on"
    assert _state(hass, f"{mac}_wallet", "text") == ADDR
    assert _state(hass, f"{mac}_pool_port", "number") == "21496"

    wallet = er.async_get(hass).async_get_entity_id("text", DOMAIN, f"{mac}_wallet")
    await hass.services.async_call(
        "text", "set_value", {"entity_id": wallet, "value": NEW_ADDR}, blocking=True
    )
    await hass.async_block_till_done()
    patch_calls = [c for c in apis.mock_calls if c[0] == "PATCH"]
    assert patch_calls[-1][2] == {"wallet": NEW_ADDR}
    # The pool account follows the new payout address.
    assert entry.data[CONF_BTC_ADDRESS] == NEW_ADDR
    assert entry.unique_id == NEW_ADDR


async def test_miner_offline_keeps_pool(hass: HomeAssistant, apis: AiohttpClientMocker) -> None:
    apis.clear_requests()
    apis.get(f"{PUBLIC_POOL_API}/client/{ADDR}", json=POOL)
    apis.get(f"{MEMPOOL_API}/blocks/tip/height", text="1")
    apis.get(f"http://{HOST}/api/system/info", status=500)
    apis.get(RELEASES, status=404)
    mac = MINER["mac"]
    await _setup(hass, {CONF_BTC_ADDRESS: ADDR, CONF_HOST: HOST, CONF_MAC: mac})
    assert _state(hass, f"{mac}_temperature") == "unavailable"
    assert _state(hass, f"{ADDR}_workers_count") == "1"


async def test_flow_reads_wallet_from_miner(hass: HomeAssistant, apis: AiohttpClientMocker) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_BTC_ADDRESS: ADDR, CONF_HOST: HOST, CONF_MAC: MINER["mac"]}


async def test_flow_rejects_bad_address(hass: HomeAssistant, apis: AiohttpClientMocker) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_BTC_ADDRESS: "not-an-address"}
    )
    assert result["errors"] == {CONF_BTC_ADDRESS: "invalid_address"}


async def test_stale_device_can_be_removed(hass: HomeAssistant, apis: AiohttpClientMocker) -> None:
    from homeassistant.helpers import device_registry as dr

    from custom_components.nerdminer import async_remove_config_entry_device

    entry = await _setup(hass, {CONF_BTC_ADDRESS: ADDR})
    reg = dr.async_get(hass)
    stale = reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "bc1qold")}
    )
    live_id = (
        er.async_get(hass)
        .async_get(er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{ADDR}_hashrate"))
        .device_id
    )
    live = reg.async_get(live_id)
    assert await async_remove_config_entry_device(hass, entry, stale)
    assert not await async_remove_config_entry_device(hass, entry, live)


async def test_transient_errors_keep_last_data(
    hass: HomeAssistant, apis: AiohttpClientMocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pool hiccups shorter than the soft window must not flap entities to unavailable."""
    import custom_components.nerdminer.coordinator as coord

    now = [1000.0]
    monkeypatch.setattr(coord.time, "monotonic", lambda: now[0])
    entry = await _setup(hass, {CONF_BTC_ADDRESS: ADDR})
    pool = entry.runtime_data.pool
    await pool.async_refresh()  # success at t=1000
    apis.clear_requests()
    apis.get(f"{PUBLIC_POOL_API}/client/{ADDR}", exc=TimeoutError)
    for _ in range(9):  # 9 failed polls within 5 min
        now[0] += 30
        await pool.async_refresh()
        assert pool.last_update_success
        assert _state(hass, f"{ADDR}_workers_count") == "1"
    now[0] += 60  # past the window
    await pool.async_refresh()
    assert not pool.last_update_success
    assert _state(hass, f"{ADDR}_workers_count") == "unavailable"
    assert "TimeoutError" in str(pool.last_exception)


async def test_online_for_slow_miner_without_live_worker(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, apis: AiohttpClientMocker
) -> None:
    """Public-Pool drops a worker 5 min after its last share; a NerdMiner shares every few hours."""
    slow = {**POOL, "workersCount": 0, "workers": []}
    slow["accounting"] = {**POOL["accounting"], "acceptedSharesLastDay": 1}
    apis.clear_requests()
    apis.get(f"{PUBLIC_POOL_API}/client/{ADDR}", json=slow)
    apis.get(f"{MEMPOOL_API}/blocks/tip/height", text="1")
    await _setup(hass, {CONF_BTC_ADDRESS: ADDR})
    assert _state(hass, f"{ADDR}_online", "binary_sensor") == "on"


async def test_firmware_update_retries_after_failed_check(
    hass: HomeAssistant, apis: AiohttpClientMocker
) -> None:
    """A failed GitHub check at boot must retry soon instead of staying unknown for 6 h."""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    mac = MINER["mac"]
    await _setup(hass, {CONF_BTC_ADDRESS: ADDR, CONF_HOST: HOST, CONF_MAC: mac})
    assert _state(hass, f"{mac}_firmware", "update") == "unknown"  # GitHub 404 in fixture
    apis.clear_requests()
    apis.get(f"http://{HOST}/api/system/info", json=MINER)
    apis.get(f"{PUBLIC_POOL_API}/client/{ADDR}", json=POOL)
    apis.get(
        RELEASES,
        json={
            "tag_name": "v1.8.3-api.5",
            "html_url": "https://example/r",
            "body": "",
            "assets": [{"name": "NerdminerV2-LocalAPI_firmware.bin", "browser_download_url": "u"}],
        },
    )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()
    assert _state(hass, f"{mac}_firmware", "update") == "off"  # installed == latest
