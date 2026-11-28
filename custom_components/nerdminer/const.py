"""Constants for the NerdMiner integration."""

DOMAIN = "nerdminer"

CONF_BTC_ADDRESS = "btc_address"
CONF_HOST = "host"
CONF_MAC = "mac"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 30  # pool polling, seconds
MINER_SCAN_INTERVAL = 10  # local API polling, seconds
NETWORK_SCAN_INTERVAL = 300  # network/price polling, seconds

PUBLIC_POOL_API = "https://public-pool.io:40557/api"
MEMPOOL_API = "https://mempool.space/api"
COINGECKO_PRICE = "https://api.coingecko.com/api/v3/simple/price"

# Firmware fork that adds the local API (mDNS _nerdminer._tcp, /api/system/info, OTA).
FIRMWARE_REPO = "hudsonbrendon/NerdMiner_v2"
FIRMWARE_ASSET = "NerdminerV2-LocalAPI_firmware.bin"

ATTRIBUTION = "Data provided by Public-Pool, mempool.space and CoinGecko"

HALVING_INTERVAL = 210_000
