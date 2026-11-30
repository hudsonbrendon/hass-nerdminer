<p align="center">
  <img src="custom_components/nerdminer/brand/logo@2x.png" alt="NerdMiner" height="128">
</p>

# NerdMiner for Home Assistant

[![Tests](https://github.com/hudsonbrendon/hass-nerdminer/actions/workflows/tests.yml/badge.svg)](https://github.com/hudsonbrendon/hass-nerdminer/actions/workflows/tests.yml)
[![Hassfest](https://github.com/hudsonbrendon/hass-nerdminer/actions/workflows/hassfest.yml/badge.svg)](https://github.com/hudsonbrendon/hass-nerdminer/actions/workflows/hassfest.yml)
[![HACS](https://github.com/hudsonbrendon/hass-nerdminer/actions/workflows/validate.yml/badge.svg)](https://github.com/hudsonbrendon/hass-nerdminer/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/hudsonbrendon/hass-nerdminer?sort=semver)](https://github.com/hudsonbrendon/hass-nerdminer/releases)
[![Downloads](https://img.shields.io/github/downloads/hudsonbrendon/hass-nerdminer/total)](https://github.com/hudsonbrendon/hass-nerdminer/releases)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2025.6.0%2B-18BCF2?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![License](https://img.shields.io/github/license/hudsonbrendon/hass-nerdminer)](LICENSE)

[NerdMiner V2](https://github.com/BitMaker-hub/NerdMiner_v2) is a solo Bitcoin "lottery"
miner on an ESP32. This integration brings three devices into Home Assistant:

| Device | Source | What you get |
|---|---|---|
| **NerdMiner pool account** | [Public-Pool](https://web.public-pool.io) API for your payout address | hashrate (10 min / 1 h), best difficulty (account and session), accepted shares (total, 10 min, 1 h, 24 h), workers, last share, session start, online |
| **Bitcoin network** | mempool.space + CoinGecko (the same sources the miner screen uses) | block height, difficulty, network hashrate, BTC price (in your HA currency), block subsidy and its value, fees, next difficulty change and date, blocks/date to halving, **your daily odds of finding a block** and expected time to one |
| **NerdMiner** (the miner itself) | local API of the [LocalAPI firmware](https://github.com/hudsonbrendon/NerdMiner_v2/blob/feat/local-api/LOCAL_API.md) | live hashrate, temperature, state, running since, total hashes, templates, 32-bit shares, blocks found, best difficulty, accepted/rejected submissions, pool difficulty, WiFi signal, memory, IP — plus **controls** |

### Why a firmware fork?

Reverse engineering the stock firmware (V1.8.3) showed it has **no network interface while
mining**: no HTTP server, no mDNS, and no OTA (its `huge_app` partition table has a single app
slot). Settings live in `/config.json` on SPIFFS and can only be changed through the
`NerdMinerAP` captive portal. So without a firmware change, Home Assistant can only see what
the pool reports. The [fork](https://github.com/hudsonbrendon/NerdMiner_v2/tree/feat/local-api)
adds a small local API, mDNS discovery (`_nerdminer._tcp`) and OTA, keeping mining untouched. Evidence (REA + Ghidra on the stock binary): [docs/firmware-re.md](docs/firmware-re.md).

### Controls (LocalAPI firmware)

- **Payout wallet**, **pool host**, **pool port**, **pool password**, **UTC offset** and **save
  stats** — saved on the miner, which restarts. Changing the wallet also moves the pool account
  device to the new address.
- **Display** on/off, **next screen**, **restart**, **reset configuration** (back to the portal).
- **Firmware update** entity: installs new releases of the fork over WiFi.

## Installation

[![Open HACS repository](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=hudsonbrendon&repository=hass-nerdminer&category=integration)

HACS → Integrations → ⋮ → Custom repositories → `https://github.com/hudsonbrendon/hass-nerdminer`
(Integration) → download → restart Home Assistant.

## Configuration

[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=nerdminer)

- **LocalAPI firmware:** the miner is discovered automatically. Confirm and the payout address
  is read from the miner. Or type its IP in *Miner host*.
- **Stock firmware:** leave the host empty and enter your **Bitcoin payout address** (the one
  typed in the `NerdMinerAP` portal). You get the pool account and network devices.

Change host/address later with **Reconfigure**; pool polling interval in **Configure**.

## Flashing the LocalAPI firmware (T-Display-S3)

First time over USB (stock firmware has no OTA):

```bash
esptool --chip esp32s3 write-flash 0x0 NerdminerV2-LocalAPI_factory.bin
```

Get it from the [releases](https://github.com/hudsonbrendon/NerdMiner_v2/releases). Then set
WiFi and wallet in the `NerdMinerAP` portal (password `MineYourCoins`). Later updates come from
the firmware update entity.

## About the odds

`Daily block odds (1 in N)` uses `hashrate × 86400 / (difficulty × 2³²)` blocks per day. With
~50 kH/s that is a few hundred billion years per block — it is a lottery ticket, and the
reward (3.125 BTC + fees) goes to your address if you ever win.

## Development

```bash
uv run --no-project --python 3.14 --with pytest-homeassistant-custom-component python -m pytest
uvx ruff check custom_components
```

Tests run against recorded payloads from Public-Pool, mempool.space and the miner API
(`tests/fixtures`).
