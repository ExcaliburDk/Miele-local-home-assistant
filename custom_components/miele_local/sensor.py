"""Sensor platform for the Miele Local integration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import register_dynamic_device_entities
from .const import (
    DOMAIN,
    MANUFACTURER,
    format_enum_label,
    is_appliance_idle_or_off,
    is_program_active_or_queued,
)

TEMP_CATEGORIES = {
    "oven",
    "cooktop",
    "fridge",
    "freezer",
    "fridge_freezer",
    "wine",
    "dishwasher",
    "washer",
    "washer_dryer",
}
SPIN_CATEGORIES = {"washer", "washer_dryer"}


def build_device_info(device: dict[str, Any], entry_id: str, base_url: str) -> dict[str, Any]:
    """Build Home Assistant DeviceInfo for a Miele appliance."""
    did = device["device_id"]
    serial = device.get("serial_number") or device.get("route") or str(did)
    tech = device.get("tech_type")
    dtype = format_enum_label(device.get("decoded_device_type"))
    model = " · ".join(p for p in (tech, dtype) if p) or "Miele Appliance"
    info: dict[str, Any] = {
        "identifiers": {(DOMAIN, "device", serial)},
        "name": device.get("name") or f"Miele {serial}",
        "manufacturer": MANUFACTURER,
        "model": model,
        "configuration_url": base_url,
        "via_device": (DOMAIN, "server", entry_id),
    }
    if device.get("xkm_release_version"):
        info["sw_version"] = f"{device.get('xkm_tech_type') or 'XKM'} v{device['xkm_release_version']}"
    return info


def build_server_device_info(entry_id: str, base_url: str, status_data: dict[str, Any]) -> dict[str, Any]:
    """Build Home Assistant DeviceInfo for the Miele Local Server hub."""
    return {
        "identifiers": {(DOMAIN, "server", entry_id)},
        "name": status_data.get("home_name") or "Miele Local Server",
        "manufacturer": "Miele Local",
        "model": "Miele Local Bridge",
        "sw_version": status_data.get("version"),
        "configuration_url": base_url,
    }


def _compute_finish_time(state: dict[str, Any], last_seen: str | None) -> datetime | None:
    """Compute a stable UTC finish timestamp when a cycle has remaining minutes."""
    if not is_program_active_or_queued(state):
        return None
    rem = state.get("RemainingMinutes")
    if rem is None or rem <= 0:
        return None
    anchor: datetime | None = None
    if last_seen:
        try:
            anchor = datetime.fromisoformat(last_seen)
            if anchor.tzinfo is None:
                anchor = anchor.replace(tzinfo=timezone.utc)
        except ValueError:
            anchor = None
    base = (anchor or datetime.now(tz=timezone.utc)).astimezone(timezone.utc)
    return (base + timedelta(minutes=int(rem))).replace(microsecond=0)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Miele Local sensor entities."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    base_url = data["base_url"]
    entry_id = data["entry_id"]

    status_data = (coordinator.data or {}).get("status", {})
    server_info = build_server_device_info(entry_id, base_url, status_data)
    async_add_entities(
        [
            MieleServerStatusSensor(coordinator, entry_id, server_info),
            MieleServerVersionSensor(coordinator, entry_id, server_info),
            MieleServerApplianceCountSensor(coordinator, entry_id, server_info),
        ]
    )

    def _build_for_device(dev: dict[str, Any]) -> list[SensorEntity]:
        dev_info = build_device_info(dev, entry_id, base_url)
        category = dev.get("category") or "appliance"
        state = dev.get("state") or {}
        entities: list[SensorEntity] = [
            MieleApplianceStatusSensor(coordinator, dev, dev_info),
            MieleApplianceProgramSensor(coordinator, dev, dev_info),
            MieleAppliancePhaseSensor(coordinator, dev, dev_info),
            MieleApplianceRemainingTimeSensor(coordinator, dev, dev_info),
            MieleApplianceFinishTimeSensor(coordinator, dev, dev_info),
            MieleApplianceElapsedTimeSensor(coordinator, dev, dev_info),
            MieleApplianceProgressSensor(coordinator, dev, dev_info),
            MieleApplianceTotalRunsSensor(coordinator, dev, dev_info),
            MieleApplianceEnergyLoggedSensor(coordinator, dev, dev_info),
            MieleApplianceWaterLoggedSensor(coordinator, dev, dev_info),
            MieleApplianceSerialSensor(coordinator, dev, dev_info),
            MieleApplianceXkmSensor(coordinator, dev, dev_info),
            MieleApplianceRemoteControlSensor(coordinator, dev, dev_info),
        ]
        if category in SPIN_CATEGORIES or state.get("SpinningSpeed") is not None:
            entities.append(MieleApplianceSpinSpeedSensor(coordinator, dev, dev_info))
        if (
            category in TEMP_CATEGORIES
            or state.get("CurrentTemperature") is not None
            or state.get("TargetTemperatureValue") is not None
        ):
            entities.append(MieleApplianceCurrentTempSensor(coordinator, dev, dev_info))
            entities.append(MieleApplianceTargetTempSensor(coordinator, dev, dev_info))
        return entities

    register_dynamic_device_entities(entry, coordinator, async_add_entities, _build_for_device)


class MieleServerBaseSensor(CoordinatorEntity, SensorEntity):
    """Base sensor for the Miele Local Server hub."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry_id: str, dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator)
        self._entry_id = entry_id
        self._dev_info = dev_info

    @property
    def device_info(self) -> dict[str, Any]:
        return self._dev_info


class MieleServerStatusSensor(MieleServerBaseSensor):
    _attr_translation_key = "server_status"
    _attr_icon = "mdi:server"

    def __init__(self, coordinator, entry_id: str, dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, entry_id, dev_info)
        self._attr_unique_id = f"miele_local_server_status_{entry_id}"

    @property
    def native_value(self) -> str | None:
        return (self.coordinator.data or {}).get("status", {}).get("status")


class MieleServerVersionSensor(MieleServerBaseSensor):
    _attr_translation_key = "server_version"
    _attr_icon = "mdi:tag-outline"

    def __init__(self, coordinator, entry_id: str, dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, entry_id, dev_info)
        self._attr_unique_id = f"miele_local_server_version_{entry_id}"

    @property
    def native_value(self) -> str | None:
        return (self.coordinator.data or {}).get("status", {}).get("version")


class MieleServerApplianceCountSensor(MieleServerBaseSensor):
    _attr_translation_key = "configured_appliances"
    _attr_icon = "mdi:counter"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry_id: str, dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, entry_id, dev_info)
        self._attr_unique_id = f"miele_local_server_count_{entry_id}"

    @property
    def native_value(self) -> int:
        return len((self.coordinator.data or {}).get("devices", []))


class MieleApplianceBaseSensor(CoordinatorEntity, SensorEntity):
    """Base sensor for a Miele appliance."""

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

    def _statistics(self) -> dict[str, Any]:
        return ((self.coordinator.data or {}).get("statistics") or {}).get(self._device_id) or {}


class MieleApplianceStatusSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "status"
    _attr_icon = "mdi:washing-machine"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_status"

    @property
    def native_value(self) -> str:
        dev = self._device()
        st = self._state()
        if st.get("DeepSleep"):
            return "Off (Deep Sleep)"
        if dev.get("last_error") and not st:
            return "Offline"
        return format_enum_label(st.get("DecodedStatus")) or "Unknown"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        dev = self._device()
        st = self._state()
        return {
            "raw_status": st.get("Status"),
            "deep_sleep": bool(st.get("DeepSleep")),
            "endpoint": dev.get("endpoint"),
            "host": dev.get("host"),
            "last_seen": dev.get("last_seen"),
            "last_error": dev.get("last_error"),
        }


class MieleApplianceProgramSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "program"
    _attr_icon = "mdi:playlist-play"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_program"

    @property
    def native_value(self) -> str | None:
        st = self._state()
        if is_appliance_idle_or_off(st):
            return None
        return format_enum_label(st.get("DecodedProgramID"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        st = self._state()
        return {
            "last_program": format_enum_label(st.get("DecodedProgramID")),
            "raw_program_id": st.get("ProgramID"),
        }


class MieleAppliancePhaseSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "phase"
    _attr_icon = "mdi:step-forward"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_phase"

    @property
    def native_value(self) -> str | None:
        st = self._state()
        if is_appliance_idle_or_off(st):
            return None
        return format_enum_label(st.get("DecodedProgramPhase"), strip_prefix=True)


class MieleApplianceRemainingTimeSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "remaining_time"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:timer-outline"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_remaining_time"

    @property
    def native_value(self) -> int | None:
        st = self._state()
        if st.get("Status") == 7:
            return 0
        if not is_program_active_or_queued(st):
            return None
        return st.get("RemainingMinutes")


class MieleApplianceFinishTimeSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "finish_time"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-check-outline"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_finish_time"

    @property
    def native_value(self) -> datetime | None:
        dev = self._device()
        return _compute_finish_time(self._state(), dev.get("last_seen"))


class MieleApplianceElapsedTimeSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "elapsed_time"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:timer-sand"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_elapsed_time"

    @property
    def native_value(self) -> int | None:
        st = self._state()
        if not is_program_active_or_queued(st):
            return None
        return st.get("ElapsedMinutes")


class MieleApplianceProgressSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "progress"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:progress-clock"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_progress"

    @property
    def native_value(self) -> float | None:
        st = self._state()
        if st.get("Status") == 7:
            return 100.0
        if not is_program_active_or_queued(st):
            return None
        return st.get("ProgressPercent")


class MieleApplianceSpinSpeedSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "spin_speed"
    _attr_native_unit_of_measurement = "rpm"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:rotate-right"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_spin_speed"

    @property
    def native_value(self) -> int | None:
        st = self._state()
        if not is_program_active_or_queued(st):
            return None
        speed = st.get("SpinningSpeed")
        return speed if speed and speed > 0 else None


class MieleApplianceCurrentTempSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "current_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_current_temp"

    @property
    def native_value(self) -> float | None:
        st = self._state()
        if is_appliance_idle_or_off(st):
            return None
        return st.get("CurrentTemperature")


class MieleApplianceTargetTempSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "target_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_target_temp"

    @property
    def native_value(self) -> float | None:
        st = self._state()
        if is_appliance_idle_or_off(st):
            return None
        return st.get("TargetTemperatureValue")


class MieleApplianceSerialSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "serial_number"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:barcode"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_serial"

    @property
    def native_value(self) -> str | None:
        dev = self._device()
        return dev.get("serial_number") or dev.get("route")


class MieleApplianceXkmSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "xkm_module"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:wifi-cog"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_xkm"

    @property
    def native_value(self) -> str | None:
        dev = self._device()
        tech = dev.get("xkm_tech_type")
        ver = dev.get("xkm_release_version")
        if tech and ver:
            return f"{tech} v{ver}"
        return tech or ver


class MieleApplianceRemoteControlSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "remote_control"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:remote"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_remote_control"

    @property
    def native_value(self) -> str | None:
        return format_enum_label(self._state().get("DecodedRemoteControl"))


class MieleApplianceTotalRunsSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "total_runs"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_total_runs"

    @property
    def native_value(self) -> int | None:
        val = self._statistics().get("total_runs")
        return int(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        stats = self._statistics()
        return {
            "completed_runs": stats.get("completed_runs"),
            "aborted_runs": stats.get("aborted_runs"),
            "failed_runs": stats.get("failed_runs"),
            "total_duration_minutes": stats.get("total_duration_minutes"),
            "avg_duration_minutes": stats.get("avg_duration_minutes"),
        }


class MieleApplianceEnergyLoggedSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "energy_logged"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:lightning-bolt"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_energy_logged"

    @property
    def native_value(self) -> float | None:
        val = self._statistics().get("total_energy_kwh")
        return float(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        stats = self._statistics()
        return {
            "program_estimates": stats.get("program_estimates") or {},
        }


class MieleApplianceWaterLoggedSensor(MieleApplianceBaseSensor):
    _attr_translation_key = "water_logged"
    _attr_device_class = SensorDeviceClass.WATER
    _attr_native_unit_of_measurement = UnitOfVolume.LITERS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:water"

    def __init__(self, coordinator, device: dict[str, Any], dev_info: dict[str, Any]) -> None:
        super().__init__(coordinator, device, dev_info)
        self._attr_unique_id = f"miele_local_{self._device_id}_water_logged"

    @property
    def native_value(self) -> float | None:
        val = self._statistics().get("total_water_litres")
        return float(val) if val is not None else None
