"""Binary sensor platform for the Miele Local integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import register_dynamic_device_entities
from .const import DOMAIN, FAILURE_STATUSES, RUNNING_STATUSES
from .sensor import build_device_info, build_server_device_info


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Miele Local binary sensors."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    base_url = data["base_url"]
    entry_id = data["entry_id"]

    status_data = (coordinator.data or {}).get("status", {})
    server_info = build_server_device_info(entry_id, base_url, status_data)
    async_add_entities([MieleServerConnectedBinarySensor(coordinator, entry_id, server_info)])

    def _build_for_device(dev: dict[str, Any]) -> list[BinarySensorEntity]:
        dev_info = build_device_info(dev, entry_id, base_url)
        return [
            MieleApplianceRunningSensor(coordinator, dev, dev_info),
            MieleApplianceDoorSensor(coordinator, dev, dev_info),
            MieleApplianceInfoSensor(coordinator, dev, dev_info),
            MieleApplianceFailureSensor(coordinator, dev, dev_info),
            MieleApplianceCommErrorSensor(coordinator, dev, dev_info),
            MieleApplianceRemoteStartReadySensor(coordinator, dev, dev_info),
            MieleApplianceDeepSleepSensor(coordinator, dev, dev_info),
        ]

    register_dynamic_device_entities(entry, coordinator, async_add_entities, _build_for_device)


class MieleServerConnectedBinarySensor(CoordinatorEntity, BinarySensorEntity):
    """Server connectivity binary sensor."""

    _attr_has_entity_name = True
    _attr_translation_key = "server_connected"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry_id: str, dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"miele_local_server_connected_{entry_id}"
        self._dev_info = dev_info

    @property
    def device_info(self) -> dict[str, Any]:
        return self._dev_info

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.last_update_success and self.coordinator.data)


class MieleApplianceBaseBinarySensor(CoordinatorEntity, BinarySensorEntity):
    """Base binary sensor for a Miele appliance."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._device_id = device["device_id"]
        self._dev_info = dev_info

    @property
    def device_info(self) -> dict[str, Any]:
        return self._dev_info

    def _device(self) -> dict[str, Any]:
        for dev in (self.coordinator.data or {}).get("devices", []):
            if dev.get("device_id") == self._device_id:
                return dev
        return {}

    def _state(self) -> dict[str, Any]:
        return self._device().get("state") or {}


class MieleApplianceRunningSensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "running"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_running"

    @property
    def is_on(self) -> bool:
        st = self._state()
        return not st.get("DeepSleep") and st.get("Status") in RUNNING_STATUSES


class MieleApplianceDoorSensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "door"
    _attr_device_class = BinarySensorDeviceClass.DOOR

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_door"

    @property
    def is_on(self) -> bool | None:
        st = self._state()
        if "SignalDoor" not in st:
            return None
        return bool(st.get("SignalDoor"))


class MieleApplianceInfoSensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "info_alert"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:information-outline"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_info_alert"

    @property
    def is_on(self) -> bool:
        return bool(self._state().get("SignalInfo"))


class MieleApplianceFailureSensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "failure"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_failure"

    @property
    def is_on(self) -> bool:
        st = self._state()
        return bool(st.get("SignalFailure") or st.get("Status") in FAILURE_STATUSES)


class MieleApplianceRemoteStartReadySensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "remote_start_ready"
    _attr_icon = "mdi:play-network-outline"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_remote_start_ready"

    @property
    def is_on(self) -> bool:
        return bool(self._state().get("RemoteStartReady"))


class MieleApplianceDeepSleepSensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "deep_sleep"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:sleep"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_deep_sleep"

    @property
    def is_on(self) -> bool:
        return bool(self._state().get("DeepSleep"))


class MieleApplianceCommErrorSensor(MieleApplianceBaseBinarySensor):
    _attr_translation_key = "communication_error"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:lan-disconnect"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_comm_error"

    @property
    def is_on(self) -> bool:
        return bool(self._device().get("last_error"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        dev = self._device()
        return {
            "last_error": dev.get("last_error"),
            "last_seen": dev.get("last_seen"),
            "endpoint": dev.get("endpoint"),
            "host": dev.get("host"),
        }
