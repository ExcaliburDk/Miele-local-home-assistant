"""Button platform for Miele Local appliance control and refresh actions."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import register_dynamic_device_entities
from .const import DOMAIN
from .sensor import build_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Miele Local button entities."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    base_url = data["base_url"]
    headers = data["headers"]
    entry_id = data["entry_id"]

    button_specs = [
        ("refresh", "refresh", "mdi:refresh", None, EntityCategory.DIAGNOSTIC),
        ("wakeup", "wakeup", "mdi:lightning-bolt", None, None),
        ("start", "start", "mdi:play", {"wake_first": True}, None),
        ("pause", "pause", "mdi:pause", None, None),
        ("stop", "stop", "mdi:stop", None, None),
    ]

    def _build_for_device(dev: dict[str, Any]) -> list[ButtonEntity]:
        dev_info = build_device_info(dev, entry_id, base_url)
        return [
            MieleActionButton(
                coordinator, dev, dev_info, base_url, headers, action, key, icon, payload, cat
            )
            for action, key, icon, payload, cat in button_specs
        ]

    register_dynamic_device_entities(entry, coordinator, async_add_entities, _build_for_device)


class MieleActionButton(CoordinatorEntity, ButtonEntity):
    """Button entity invoking a Miele Local REST control action."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator,
        device: dict[str, Any],
        dev_info: dict[str, Any],
        base_url: str,
        headers: dict[str, str],
        action: str,
        translation_key: str,
        icon: str,
        payload: dict[str, Any] | None = None,
        entity_category: EntityCategory | None = None,
    ) -> None:
        super().__init__(coordinator)
        self._device_id = device["device_id"]
        self._dev_info = dev_info
        self._base_url = base_url
        self._headers = headers
        self._action = action
        self._payload = payload
        self._attr_translation_key = translation_key
        self._attr_icon = icon
        self._attr_unique_id = f"miele_local_{self._device_id}_{action}"
        if entity_category is not None:
            self._attr_entity_category = entity_category

    @property
    def device_info(self) -> dict[str, Any]:
        return self._dev_info

    async def async_press(self) -> None:
        """Send POST action to Miele Local Server."""
        url = f"{self._base_url}/devices/{self._device_id}/{self._action}"
        session = async_get_clientsession(self.hass)
        try:
            async with session.post(url, headers=self._headers, json=self._payload) as resp:
                if resp.status == 200:
                    await self.coordinator.async_request_refresh()
                else:
                    _LOGGER.warning(
                        "Miele Local action '%s' failed for device %s (HTTP %s): %s",
                        self._action,
                        self._device_id,
                        resp.status,
                        await resp.text(),
                    )
        except Exception as err:
            _LOGGER.error("Error calling %s for Miele device %s: %s", self._action, self._device_id, err)
