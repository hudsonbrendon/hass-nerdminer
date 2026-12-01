# REA RE — NerdMiner stock V1.8.3 (T-Display-S3, build of 2026-05-17)

Target: the stock app image (`0x10000_firmware.bin`) wrapped as ELF by a small ESP32-S3 image→ELF wrapper
(ESP32-S3 segments: DROM 0x3c0d0020, IROM 0x42000020, IRAM 0x40374000), analysed with
the REA CLI (REA 6.4.0 CLI + Ghidra 12.1.4, REA_GHIDRA_LANGUAGE_ID=Xtensa:LE:32:default).
The REA MCP server alone rejects it (`unsupported ELF architecture`, Ghidra not configured there).

| Question | Evidence | Finding |
|---|---|---|
| Network endpoints / URLs | ev_41a363ee54aa… (search) | stratum subscribe/authorize/submit/suggest_difficulty, mempool.space height/hashrate/fees, `/config.json`, `NerdMinerAP`, `public-pool.io`, WiFiManager OTA page |
| HTTP routes present | ev_4c2abe8053c1… (search) | only WiFiManager: /wifi /0wifi /wifisave /param /paramsave /info /update /status /erase /close /exit /restart. No /api. Price from api.blockchain.com (older commit than current source, which uses CoinGecko) |
| Who serves them | ev_ffaa140a01d0… (trace /wifisave) | route table built in FUN_420204c8 (WiFiManager::setupHTTPServer) |
| When the server starts | ev_0333d63a4c40… (xrefs FUN_420204c8 → FUN_42022138), ev_2010bb46775… (xrefs FUN_42022138 → FUN_420252cc), ev_94364eee5d51… (decompile FUN_420252cc) | only caller chain is startConfigPortal ("Disabling STA" → "Enabling AP" → "setupConfigPortal"). While mining (STA) there is no HTTP server |
| OTA possible? | partition table 0x8000 (gen_esp32part) | huge_app: single ota_0 3 MB slot → Update has no target; first flash of a new firmware needs USB |

Conclusion: stock firmware exposes nothing on the LAN while mining → Home Assistant could only
read the pool. Hence the LocalAPI fork (hudsonbrendon/NerdMiner_v2, feat/local-api).

## Stack overflow in the merkle root string (fixed in api.7)

| Evidence | Finding |
|---|---|
| ev_15468894a601… (trace "merkle sha") | string at 0x3c18b076 referenced from FUN_42009a08 (calculateMiningData) |
| ev_3a701c7d5262… (decompile FUN_42009a08) | loop at decompile lines 177–182 writes 64 hex chars from `local_98` (frame −0x98) with `%02x`; line 183 `uStack_57 = 0` stores at frame −0x57, i.e. offset 0x41 = 65 from the buffer start → `merkle_root[65] = 0` on a `char[65]`, one byte past the end, on every new job |

The same binary is the user's flashed V1.8.3 build; the device showed `interrupt_watchdog`
resets every few hours (reset_reason from api.5) before the fix.
