"""Config flow: payout address and/or miner host (LocalAPI firmware, discovered over mDNS)."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import MinerApi, NerdMinerApiError, PoolApi, pool_api_url
from .const import (
    CONF_BTC_ADDRESS,
    CONF_HOST,
    CONF_MAC,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

BTC_ADDRESS_RE = re.compile(r"^(bc1|[13])[a-zA-HJ-NP-Z0-9]{25,89}$")


class NerdMinerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    _host: str | None = None
    _miner: dict[str, Any] | None = None

    async def _validate(self, address: str, host: str) -> tuple[dict[str, Any], dict[str, str]]:
        """Returns (entry data, errors). The miner's own wallet fills a blank address."""
        session = async_get_clientsession(self.hass)
        data: dict[str, Any] = {}
        pool_base = pool_api_url(None, None)
        if host:
            try:
                info = await MinerApi(session, host).info()
            except NerdMinerApiError:
                return {}, {CONF_HOST: "cannot_connect_miner"}
            cfg = info.get("config", {})
            address = address or cfg.get("wallet", "")
            pool_base = pool_api_url(cfg.get("pool_url"), cfg.get("pool_port"))
            data.update({CONF_HOST: host, CONF_MAC: info.get("mac")})
        if not BTC_ADDRESS_RE.match(address):
            return {}, {CONF_BTC_ADDRESS: "invalid_address"}
        try:
            await PoolApi(session, pool_base).client(address)
        except NerdMinerApiError:
            return {}, {"base": "cannot_connect"}
        data[CONF_BTC_ADDRESS] = address
        return data, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._validate(
                user_input.get(CONF_BTC_ADDRESS, "").strip(), user_input.get(CONF_HOST, "").strip()
            )
            if not errors:
                await self.async_set_unique_id(data[CONF_BTC_ADDRESS])
                self._abort_if_unique_id_configured(updates=data)
                return self.async_create_entry(title=_title(data), data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Optional(CONF_HOST): str, vol.Optional(CONF_BTC_ADDRESS): str}
            ),
            errors=errors,
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        host = str(discovery_info.ip_address)
        try:
            info = await MinerApi(async_get_clientsession(self.hass), host).info()
        except NerdMinerApiError:
            return self.async_abort(reason="cannot_connect_miner")
        wallet = info.get("config", {}).get("wallet", "")
        # An entry for this wallet just gets the (new) host; otherwise ask the user.
        for entry in self._async_current_entries():
            if entry.data.get(CONF_MAC) == info.get("mac") or entry.unique_id == wallet:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_HOST: host, CONF_MAC: info.get("mac")}
                )
                return self.async_abort(reason="already_configured")
        await self.async_set_unique_id(wallet or info.get("mac"))
        self._abort_if_unique_id_configured()
        self._host, self._miner = host, info
        self.context["title_placeholders"] = {"name": info.get("hostname") or host}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._host and self._miner is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._validate("", self._host)
            if not errors:
                return self.async_create_entry(title=_title(data), data=data)
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={
                "host": self._host,
                "wallet": self._miner.get("config", {}).get("wallet", "?"),
            },
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data, errors = await self._validate(
                user_input.get(CONF_BTC_ADDRESS, "").strip(), user_input.get(CONF_HOST, "").strip()
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, unique_id=data[CONF_BTC_ADDRESS], title=_title(data), data=data
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_HOST, default=entry.data.get(CONF_HOST, "")): str,
                    vol.Optional(CONF_BTC_ADDRESS, default=entry.data[CONF_BTC_ADDRESS]): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:  # noqa: ARG004
        return NerdMinerOptionsFlow()


def _title(data: dict[str, Any]) -> str:
    return f"NerdMiner ({data[CONF_BTC_ADDRESS][:10]}…)"


class NerdMinerOptionsFlow(OptionsFlow):
    """Pool polling interval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                        int, vol.Range(min=10, max=3600)
                    )
                }
            ),
        )
