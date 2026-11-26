"""Config flow for the Miele Local integration."""

from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import build_auth_headers
from .const import (
    CONF_API_KEY,
    CONF_IP_ADDRESS,
    CONF_PORT,
    CONF_UPDATE_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)


class InvalidAuthError(Exception):
    """Raised when Miele Local Server rejects the Bearer API key."""


class WrongServiceError(Exception):
    """Raised when the target host is not a Miele Local Server."""


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Validate user input by calling GET /api on Miele Local Server."""
    ip = data[CONF_IP_ADDRESS].strip()
    port = int(data[CONF_PORT])
    headers = build_auth_headers(data.get(CONF_API_KEY))
    url = f"http://{ip}:{port}/api"

    session = async_get_clientsession(hass)
    async with asyncio.timeout(5):
        async with session.get(url, headers=headers) as response:
            if response.status == 401:
                raise InvalidAuthError
            if response.status != 200:
                raise ConnectionError(f"HTTP {response.status}")
            payload = await response.json()
            if payload.get("service") != "Miele Local":
                raise WrongServiceError
            return payload


class MieleLocalConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow for Miele Local."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered_host: str = ""
        self._discovered_port: int = DEFAULT_PORT

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry):
        """Return the options flow handler."""
        return MieleLocalOptionsFlowHandler()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle manual configuration step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                await validate_input(self.hass, user_input)
            except InvalidAuthError:
                errors["base"] = "invalid_auth"
            except WrongServiceError:
                errors["base"] = "not_miele_local"
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                unique = f"miele_local_{user_input[CONF_IP_ADDRESS].strip()}_{user_input[CONF_PORT]}"
                await self.async_set_unique_id(unique)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Miele Local ({user_input[CONF_IP_ADDRESS].strip()})",
                    data={
                        CONF_IP_ADDRESS: user_input[CONF_IP_ADDRESS].strip(),
                        CONF_PORT: int(user_input[CONF_PORT]),
                        CONF_UPDATE_INTERVAL: int(
                            user_input.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
                        ),
                        CONF_API_KEY: (user_input.get(CONF_API_KEY) or "").strip(),
                    },
                )

        data_schema = vol.Schema(
            {
                vol.Required(CONF_IP_ADDRESS): str,
                vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
                vol.Required(CONF_UPDATE_INTERVAL, default=DEFAULT_UPDATE_INTERVAL): int,
                vol.Optional(CONF_API_KEY, default=""): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=data_schema, errors=errors)

    async def async_step_zeroconf(self, discovery_info: Any) -> FlowResult:
        """Handle mDNS discovery of miele-local."""
        host = str(getattr(discovery_info, "host", ""))
        port = int(getattr(discovery_info, "port", DEFAULT_PORT) or DEFAULT_PORT)

        try:
            payload = await validate_input(
                self.hass,
                {CONF_IP_ADDRESS: host, CONF_PORT: port},
            )
            if payload.get("service") != "Miele Local":
                return self.async_abort(reason="not_miele_local")
        except InvalidAuthError:
            # Server has MIELE_API_KEYS enabled; prompt user to finish via manual config
            self._discovered_host = host
            self._discovered_port = port
            return await self.async_step_user(
                {CONF_IP_ADDRESS: host, CONF_PORT: port, CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL}
            )
        except Exception:
            return self.async_abort(reason="cannot_connect")

        unique = f"miele_local_{host}_{port}"
        await self.async_set_unique_id(unique)
        self._abort_if_unique_id_configured()

        self._discovered_host = host
        self._discovered_port = port
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Confirm discovered Miele Local Server."""
        if user_input is not None:
            return self.async_create_entry(
                title=f"Miele Local ({self._discovered_host})",
                data={
                    CONF_IP_ADDRESS: self._discovered_host,
                    CONF_PORT: self._discovered_port,
                    CONF_UPDATE_INTERVAL: DEFAULT_UPDATE_INTERVAL,
                    CONF_API_KEY: "",
                },
            )

        return self.async_show_form(
            step_id="confirm",
            description_placeholders={
                "ip": self._discovered_host,
                "port": str(self._discovered_port),
            },
        )


class MieleLocalOptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for Miele Local."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Update connection and polling options."""
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}

        if user_input is not None:
            try:
                await validate_input(self.hass, user_input)
            except InvalidAuthError:
                errors["base"] = "invalid_auth"
            except WrongServiceError:
                errors["base"] = "not_miele_local"
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_IP_ADDRESS: user_input[CONF_IP_ADDRESS].strip(),
                        CONF_PORT: int(user_input[CONF_PORT]),
                        CONF_UPDATE_INTERVAL: int(user_input[CONF_UPDATE_INTERVAL]),
                        CONF_API_KEY: (user_input.get(CONF_API_KEY) or "").strip(),
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_IP_ADDRESS, default=current.get(CONF_IP_ADDRESS, "")): str,
                vol.Required(CONF_PORT, default=current.get(CONF_PORT, DEFAULT_PORT)): int,
                vol.Required(
                    CONF_UPDATE_INTERVAL,
                    default=current.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL),
                ): int,
                vol.Optional(CONF_API_KEY, default=current.get(CONF_API_KEY, "")): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
