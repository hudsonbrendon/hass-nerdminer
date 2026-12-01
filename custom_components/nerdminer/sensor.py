"""Sensors: pool account, Bitcoin network (with solo odds) and the local miner."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import HALVING_INTERVAL
from .coordinator import NerdMinerConfigEntry, NerdMinerRuntimeData
from .entity import NerdMinerEntity

KHS = "kH/s"
SAT_VB = "sat/vB"

type Data = dict[str, Any]


@dataclass(frozen=True, kw_only=True)
class NerdMinerSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Data, NerdMinerRuntimeData], Any]


def _ts(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _acc(d: Data, key: str) -> Any:
    return (d.get("accounting") or {}).get(key)


def _pool_hashrate_hs(d: Data) -> float | None:
    """Address hashrate in H/s (pool 10-min average, else the sum of live workers)."""
    if (h := _num(_acc(d, "hashRateLast10Minutes"))) is not None:
        return h
    workers = d.get("workers") or []
    return sum(_num(w.get("hashRate")) or 0 for w in workers) if workers else None


def _khs(hs: float | None) -> float | None:
    return None if hs is None else hs / 1000


def _my_hashrate_hs(rt: NerdMinerRuntimeData) -> float | None:
    """Best known own hashrate: pool view of the address, else the miner's local counter."""
    pool = _pool_hashrate_hs(rt.pool.data or {})
    if pool:
        return pool
    if rt.miner and rt.miner.data:
        return (_num(rt.miner.data.get("hashrate_khs")) or 0) * 1000
    return pool


def _blocks_per_day(d: Data, rt: NerdMinerRuntimeData) -> float | None:
    """Expected blocks per day solo: hashrate * 86400 / (difficulty * 2^32)."""
    hs, diff = _my_hashrate_hs(rt), _num(d.get("difficulty"))
    if not hs or not diff:
        return None
    return hs * 86400 / (diff * 2**32)


def _one_in(d: Data, rt: NerdMinerRuntimeData) -> float | None:
    bpd = _blocks_per_day(d, rt)
    return 1 / bpd if bpd else None


def _years_to_block(d: Data, rt: NerdMinerRuntimeData) -> float | None:
    bpd = _blocks_per_day(d, rt)
    return 1 / (bpd * 365.25) if bpd else None


def _subsidy(d: Data) -> float | None:
    height = d.get("height")
    return None if height is None else 50 / 2 ** (height // HALVING_INTERVAL)


def _halving_blocks(d: Data) -> int | None:
    height = d.get("height")
    return None if height is None else HALVING_INTERVAL - height % HALVING_INTERVAL


def _halving_date(d: Data) -> datetime | None:
    blocks, avg_ms = _halving_blocks(d), (d.get("adjustment") or {}).get("timeAvg")
    if blocks is None or not avg_ms:
        return None
    eta = dt_util.utcnow() + timedelta(milliseconds=blocks * avg_ms)
    return eta.replace(minute=0, second=0, microsecond=0)


def _retarget_date(d: Data) -> datetime | None:
    ms = (d.get("adjustment") or {}).get("estimatedRetargetDate")
    if not ms:
        return None
    return dt_util.utc_from_timestamp(ms / 1000).replace(second=0, microsecond=0)


def _reward_value(d: Data) -> float | None:
    subsidy, price = _subsidy(d), _num(d.get("price"))
    return None if subsidy is None or price is None else subsidy * price


def _boot_time(d: Data) -> datetime | None:
    uptime = d.get("uptime_s")
    if uptime is None:
        return None
    return (dt_util.utcnow() - timedelta(seconds=uptime)).replace(microsecond=0)


def _workers_max(d: Data, key: str) -> float | None:
    values = [_num(w.get(key)) for w in d.get("workers") or []]
    values = [v for v in values if v is not None]
    return max(values) if values else None


def _workers_ts(d: Data, key: str, pick: Callable[..., datetime]) -> datetime | None:
    stamps = [t for w in d.get("workers") or [] if (t := _ts(w.get(key)))]
    return pick(stamps) if stamps else None


MEASURE = SensorStateClass.MEASUREMENT
TOTAL_INC = SensorStateClass.TOTAL_INCREASING
DIAG = EntityCategory.DIAGNOSTIC

POOL_SENSORS: tuple[NerdMinerSensorDescription, ...] = (
    NerdMinerSensorDescription(
        key="hashrate",
        native_unit_of_measurement=KHS,
        state_class=MEASURE,
        suggested_display_precision=2,
        value_fn=lambda d, rt: _khs(_pool_hashrate_hs(d)),
    ),
    NerdMinerSensorDescription(
        key="hashrate_1h",
        native_unit_of_measurement=KHS,
        state_class=MEASURE,
        suggested_display_precision=2,
        value_fn=lambda d, rt: _khs(_num(_acc(d, "hashRateLastHour"))),
    ),
    NerdMinerSensorDescription(
        key="best_difficulty",
        state_class=MEASURE,
        suggested_display_precision=3,
        value_fn=lambda d, rt: _num(d.get("bestDifficulty")),
    ),
    NerdMinerSensorDescription(
        key="worker_best_difficulty",
        state_class=MEASURE,
        suggested_display_precision=3,
        value_fn=lambda d, rt: _workers_max(d, "bestDifficulty"),
    ),
    NerdMinerSensorDescription(
        key="workers_count",
        state_class=MEASURE,
        value_fn=lambda d, rt: d.get("workersCount"),
    ),
    NerdMinerSensorDescription(
        key="accepted_shares",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: _acc(d, "totalAcceptedShares"),
    ),
    NerdMinerSensorDescription(
        key="accepted_shares_10min",
        state_class=MEASURE,
        value_fn=lambda d, rt: _acc(d, "acceptedSharesLast10Minutes"),
    ),
    NerdMinerSensorDescription(
        key="accepted_shares_hour",
        state_class=MEASURE,
        value_fn=lambda d, rt: _acc(d, "acceptedSharesLastHour"),
    ),
    NerdMinerSensorDescription(
        key="accepted_shares_day",
        state_class=MEASURE,
        value_fn=lambda d, rt: _acc(d, "acceptedSharesLastDay"),
    ),
    NerdMinerSensorDescription(
        key="credited_difficulty",
        state_class=TOTAL_INC,
        suggested_display_precision=2,
        value_fn=lambda d, rt: _num(_acc(d, "totalCreditedDifficulty")),
    ),
    NerdMinerSensorDescription(
        key="credited_difficulty_day",
        state_class=MEASURE,
        suggested_display_precision=2,
        value_fn=lambda d, rt: _num(_acc(d, "creditedDifficultyLastDay")),
    ),
    NerdMinerSensorDescription(
        key="block_candidates",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: _acc(d, "blockCandidateCount"),
    ),
    NerdMinerSensorDescription(
        key="last_share",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d, rt: _ts(_acc(d, "latestShareAt")),
    ),
    NerdMinerSensorDescription(
        key="last_seen",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d, rt: _workers_ts(d, "lastSeen", max),
    ),
    NerdMinerSensorDescription(
        key="start_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d, rt: _workers_ts(d, "startTime", min),
    ),
)

NETWORK_SENSORS: tuple[NerdMinerSensorDescription, ...] = (
    NerdMinerSensorDescription(
        key="block_height",
        state_class=MEASURE,
        value_fn=lambda d, rt: d.get("height"),
    ),
    NerdMinerSensorDescription(
        key="network_difficulty",
        state_class=MEASURE,
        suggested_display_precision=0,
        value_fn=lambda d, rt: _num(d.get("difficulty")),
    ),
    NerdMinerSensorDescription(
        key="network_hashrate",
        native_unit_of_measurement="EH/s",
        state_class=MEASURE,
        suggested_display_precision=1,
        value_fn=lambda d, rt: (_num(d.get("network_hashrate")) or 0) / 1e18 or None,
    ),
    NerdMinerSensorDescription(
        key="btc_price",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=0,
        value_fn=lambda d, rt: _num(d.get("price")),
    ),
    NerdMinerSensorDescription(
        key="block_reward",
        native_unit_of_measurement="BTC",
        suggested_display_precision=3,
        value_fn=lambda d, rt: _subsidy(d),
    ),
    NerdMinerSensorDescription(
        key="block_reward_value",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=0,
        value_fn=lambda d, rt: _reward_value(d),
    ),
    NerdMinerSensorDescription(
        key="fee_fastest",
        native_unit_of_measurement=SAT_VB,
        state_class=MEASURE,
        value_fn=lambda d, rt: (d.get("fees") or {}).get("fastestFee"),
    ),
    NerdMinerSensorDescription(
        key="fee_half_hour",
        native_unit_of_measurement=SAT_VB,
        state_class=MEASURE,
        value_fn=lambda d, rt: (d.get("fees") or {}).get("halfHourFee"),
    ),
    NerdMinerSensorDescription(
        key="fee_hour",
        native_unit_of_measurement=SAT_VB,
        state_class=MEASURE,
        value_fn=lambda d, rt: (d.get("fees") or {}).get("hourFee"),
    ),
    NerdMinerSensorDescription(
        key="fee_economy",
        native_unit_of_measurement=SAT_VB,
        state_class=MEASURE,
        value_fn=lambda d, rt: (d.get("fees") or {}).get("economyFee"),
    ),
    NerdMinerSensorDescription(
        key="fee_minimum",
        native_unit_of_measurement=SAT_VB,
        state_class=MEASURE,
        value_fn=lambda d, rt: (d.get("fees") or {}).get("minimumFee"),
    ),
    NerdMinerSensorDescription(
        key="blocks_to_retarget",
        state_class=MEASURE,
        value_fn=lambda d, rt: (d.get("adjustment") or {}).get("remainingBlocks"),
    ),
    NerdMinerSensorDescription(
        key="previous_retarget",
        native_unit_of_measurement=PERCENTAGE,
        state_class=MEASURE,
        suggested_display_precision=2,
        value_fn=lambda d, rt: (d.get("adjustment") or {}).get("previousRetarget"),
    ),
    NerdMinerSensorDescription(
        key="block_time_avg",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=MEASURE,
        suggested_display_precision=1,
        value_fn=lambda d, rt: (_num((d.get("adjustment") or {}).get("timeAvg")) or 0) / 60000
        or None,
    ),
    NerdMinerSensorDescription(
        key="difficulty_change",
        native_unit_of_measurement=PERCENTAGE,
        state_class=MEASURE,
        suggested_display_precision=2,
        value_fn=lambda d, rt: (d.get("adjustment") or {}).get("difficultyChange"),
    ),
    NerdMinerSensorDescription(
        key="retarget_progress",
        native_unit_of_measurement=PERCENTAGE,
        state_class=MEASURE,
        suggested_display_precision=1,
        value_fn=lambda d, rt: (d.get("adjustment") or {}).get("progressPercent"),
    ),
    NerdMinerSensorDescription(
        key="next_retarget",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d, rt: _retarget_date(d),
    ),
    NerdMinerSensorDescription(
        key="blocks_to_halving",
        state_class=MEASURE,
        value_fn=lambda d, rt: _halving_blocks(d),
    ),
    NerdMinerSensorDescription(
        key="halving_date",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d, rt: _halving_date(d),
    ),
    NerdMinerSensorDescription(
        key="block_odds_per_day",
        state_class=MEASURE,
        suggested_display_precision=0,
        value_fn=_one_in,
    ),
    NerdMinerSensorDescription(
        key="expected_time_to_block",
        native_unit_of_measurement=UnitOfTime.YEARS,
        state_class=MEASURE,
        suggested_display_precision=0,
        value_fn=_years_to_block,
    ),
)

MINER_SENSORS: tuple[NerdMinerSensorDescription, ...] = (
    NerdMinerSensorDescription(
        key="miner_hashrate",
        native_unit_of_measurement=KHS,
        state_class=MEASURE,
        suggested_display_precision=1,
        value_fn=lambda d, rt: _num(d.get("hashrate_khs")),
    ),
    NerdMinerSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=MEASURE,
        suggested_display_precision=0,
        value_fn=lambda d, rt: _num(d.get("temperature_c")),
    ),
    NerdMinerSensorDescription(
        key="state",
        device_class=SensorDeviceClass.ENUM,
        options=["hashing", "connecting", "waiting_config"],
        value_fn=lambda d, rt: d.get("state"),
    ),
    NerdMinerSensorDescription(
        key="boot_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d, rt: _boot_time(d),
    ),
    NerdMinerSensorDescription(
        key="screen",
        value_fn=lambda d, rt: None if d.get("screen") is None else d["screen"] + 1,
    ),
    NerdMinerSensorDescription(
        key="total_hashes",
        state_class=TOTAL_INC,
        suggested_display_precision=0,
        value_fn=lambda d, rt: d.get("total_hashes"),
    ),
    NerdMinerSensorDescription(
        key="templates",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: d.get("templates"),
    ),
    NerdMinerSensorDescription(
        key="shares_32bit",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: d.get("shares_32bit"),
    ),
    NerdMinerSensorDescription(
        key="blocks_found",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: d.get("blocks_found"),
    ),
    NerdMinerSensorDescription(
        key="miner_best_difficulty",
        state_class=MEASURE,
        suggested_display_precision=4,
        value_fn=lambda d, rt: _num(d.get("best_difficulty")),
    ),
    NerdMinerSensorDescription(
        key="best_hash_difficulty",
        state_class=MEASURE,
        suggested_display_precision=4,
        value_fn=lambda d, rt: _num(d.get("best_hash_difficulty")),
    ),
    NerdMinerSensorDescription(
        key="miner_accepted",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: d.get("accepted"),
    ),
    NerdMinerSensorDescription(
        key="miner_rejected",
        state_class=TOTAL_INC,
        value_fn=lambda d, rt: d.get("rejected"),
    ),
    NerdMinerSensorDescription(
        key="pool_difficulty",
        state_class=MEASURE,
        suggested_display_precision=5,
        value_fn=lambda d, rt: _num(d.get("pool_difficulty")),
    ),
    NerdMinerSensorDescription(
        key="reset_reason",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "power_on",
            "software",
            "panic",
            "interrupt_watchdog",
            "task_watchdog",
            "watchdog",
            "brownout",
            "deep_sleep",
            "external",
            "unknown",
        ],
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("reset_reason"),
    ),
    NerdMinerSensorDescription(
        key="rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=MEASURE,
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("rssi"),
    ),
    NerdMinerSensorDescription(
        key="free_heap",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        state_class=MEASURE,
        suggested_unit_of_measurement=UnitOfInformation.KIBIBYTES,
        suggested_display_precision=0,
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("free_heap"),
    ),
    NerdMinerSensorDescription(
        key="hostname",
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("hostname"),
    ),
    NerdMinerSensorDescription(
        key="candidates_16bit",
        state_class=TOTAL_INC,
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("candidates_16bit"),
    ),
    NerdMinerSensorDescription(
        key="ip_address",
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("ip"),
    ),
    NerdMinerSensorDescription(
        key="wifi_ssid",
        entity_category=DIAG,
        value_fn=lambda d, rt: d.get("ssid"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NerdMinerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    rt = entry.runtime_data
    entities: list[NerdMinerSensor] = [NerdMinerSensor(rt.pool, entry, d) for d in POOL_SENSORS]
    entities += [NerdMinerSensor(rt.network, entry, d) for d in NETWORK_SENSORS]
    if rt.miner:
        entities += [NerdMinerSensor(rt.miner, entry, d) for d in MINER_SENSORS]
    async_add_entities(entities)


class NerdMinerSensor(NerdMinerEntity, SensorEntity):
    entity_description: NerdMinerSensorDescription

    def __init__(self, coordinator, entry, description: NerdMinerSensorDescription) -> None:  # type: ignore[no-untyped-def]
        super().__init__(coordinator, entry, description.key)
        self.entity_description = description
        if description.device_class == SensorDeviceClass.MONETARY:
            self._attr_native_unit_of_measurement = coordinator.hass.config.currency

    _boot: datetime | None = None

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        value = self.entity_description.value_fn(self.data, self.entry.runtime_data)
        if self.entity_description.key == "boot_time" and value is not None:
            # now - uptime jitters by poll latency; only a real reboot moves it (> 2 min).
            if self._boot is None or abs((value - self._boot).total_seconds()) > 120:
                self._boot = value
            return self._boot
        return value
