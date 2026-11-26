"""Diagnostics support for Miele Local."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN

SENSITIVE_KEYS = {"group_id", "group_key", "api_key"}


def _mask_serial(value: Any) -> Any:
    if not isinstance(value, str) or len(value) < 4:
        return value
    end = min(9, len(value))
    return f"{value[:2]}{'x' * (end - 2)}{value[end:]}"


def _sanitize(obj: Any) -> Any:
    if isinstance(obj, dict):
        result: dict[str, Any] = {}
        for key, val in obj.items():
            if key in SENSITIVE_KEYS:
                result[key] = "**redacted**"
            elif key in {"serial_number", "route", "FabNumber"}:
                result[key] = _mask_serial(val)
            else:
                result[key] = _sanitize(val)
        return result
    if isinstance(obj, list):
        return [_sanitize(item) for item in obj]
    return obj


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a Miele Local config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    return {
        "entry": _sanitize(dict(entry.data)),
        "options": _sanitize(dict(entry.options)),
        "data": _sanitize(coordinator.data),
    }
