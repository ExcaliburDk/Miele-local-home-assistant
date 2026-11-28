"""The Miele Local integration."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Any, Callable

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_API_KEY,
    CONF_IP_ADDRESS,
    CONF_PORT,
    CONF_UPDATE_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    PLATFORMS,
)

_LOGGER = logging.getLogger(__name__)


def build_auth_headers(api_key: str | None) -> dict[str, str]:
    """Build optional Bearer authorization headers."""
    token = (api_key or "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _event_timestamp_iso(event: dict[str, Any]) -> str | None:
    """Convert an SSE event timestamp (epoch float or ISO string) to UTC ISO format."""
    ts = event.get("timestamp")
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
    if isinstance(ts, str) and ts.strip():
        return ts.strip()
    return None


def apply_sse_event(current_data: dict[str, Any] | None, event: dict[str, Any]) -> tuple[dict[str, Any] | None, bool]:
    """Merge an SSE device_update payload into coordinator data.

    Returns (updated_data, new_device_discovered).
    """
    if not current_data or event.get("type") != "device_update":
        return current_data, False

    devices = [dict(dev) for dev in current_data.get("devices", [])]
    status_info = dict(current_data.get("status") or {})
    statistics = dict(current_data.get("statistics") or {})
    device_id = event.get("device_id")
    full_device = event.get("device")
    new_state = event.get("state")
    ts_iso = _event_timestamp_iso(event)

    if isinstance(full_device, dict) and full_device.get("device_id") is not None:
        did = full_device["device_id"]
        merged_device = dict(full_device)
        if ts_iso and not merged_device.get("last_seen"):
            merged_device["last_seen"] = ts_iso
        for idx, existing in enumerate(devices):
            if existing.get("device_id") == did:
                devices[idx] = merged_device
                return {"devices": devices, "status": status_info, "statistics": statistics}, False
        devices.append(merged_device)
        return {"devices": devices, "status": status_info, "statistics": statistics}, True

    if device_id is not None and isinstance(new_state, dict):
        for idx, existing in enumerate(devices):
            if existing.get("device_id") == device_id:
                updated = dict(existing)
                updated["state"] = new_state
                updated["last_error"] = None
                if ts_iso:
                    updated["last_seen"] = ts_iso
                devices[idx] = updated
                return {"devices": devices, "status": status_info, "statistics": statistics}, False

    return current_data, False


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Miele Local from a config entry."""
    config = {**entry.data, **entry.options}
    ip = config[CONF_IP_ADDRESS]
    port = config.get(CONF_PORT, DEFAULT_PORT)
    interval = config.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
    api_key = config.get(CONF_API_KEY)

    base_url = f"http://{ip}:{port}"
    headers = build_auth_headers(api_key)
    session = async_get_clientsession(hass)

    cached_statistics: dict[int, dict[str, Any]] = {}

    async def async_get_data() -> dict[str, Any]:
        """Fetch /devices, /status, and per-device /statistics from Miele Local Server."""
        try:
            async with asyncio.timeout(15):
                async with session.get(f"{base_url}/devices", headers=headers) as resp_devices:
                    if resp_devices.status == 401:
                        raise UpdateFailed("Authentication rejected (check API key)")
                    if resp_devices.status != 200:
                        raise UpdateFailed(f"Devices API returned HTTP {resp_devices.status}")
                    devices_json = await resp_devices.json()

                async with session.get(f"{base_url}/status", headers=headers) as resp_status:
                    if resp_status.status != 200:
                        raise UpdateFailed(f"Status API returned HTTP {resp_status.status}")
                    status_info = await resp_status.json()

                devices_list = list(
                    (
                        devices_json.get("devices", devices_json)
                        if isinstance(devices_json, dict)
                        else devices_json
                    )
                    or []
                )

                for dev in devices_list:
                    did = dev.get("device_id")
                    if did is None:
                        continue
                    try:
                        async with session.get(
                            f"{base_url}/devices/{did}/statistics?days=0",
                            headers=headers,
                        ) as resp_stats:
                            if resp_stats.status == 200:
                                stats_json = await resp_stats.json()
                                if isinstance(stats_json, dict):
                                    cached_statistics[did] = stats_json
                    except Exception:
                        pass

                return {
                    "devices": devices_list,
                    "status": dict(status_info or {}),
                    "statistics": dict(cached_statistics),
                }
        except UpdateFailed:
            raise
        except Exception as err:
            raise UpdateFailed(f"Error connecting to Miele Local Server: {err}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        name=f"{DOMAIN}_{entry.entry_id}",
        update_method=async_get_data,
        update_interval=timedelta(seconds=interval),
    )

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "base_url": base_url,
        "headers": headers,
        "entry_id": entry.entry_id,
    }

    entry.async_create_background_task(
        hass,
        sse_listener(coordinator, base_url, headers),
        f"miele_local_sse_{entry.entry_id}",
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(update_listener))
    return True


async def update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload integration when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


async def sse_listener(
    coordinator: DataUpdateCoordinator,
    base_url: str,
    headers: dict[str, str],
) -> None:
    """Listen to Miele Local /events SSE stream for instant push updates."""
    session = async_get_clientsession(coordinator.hass)
    url = f"{base_url}/events"
    sock_timeout = aiohttp.ClientTimeout(total=None, sock_read=90)

    while True:
        try:
            async with session.get(url, headers=headers, timeout=sock_timeout) as response:
                if response.status != 200:
                    _LOGGER.warning("Miele Local SSE returned HTTP %s, retrying in 10s", response.status)
                else:
                    async for raw_line in response.content:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line.startswith("data:"):
                            continue
                        payload_str = line[5:].strip()
                        try:
                            event = json.loads(payload_str)
                        except json.JSONDecodeError:
                            continue

                        prev_status = None
                        did = event.get("device_id")
                        if did is not None and coordinator.data:
                            for dev in coordinator.data.get("devices", []):
                                if dev.get("device_id") == did:
                                    prev_status = (dev.get("state") or {}).get("Status")
                                    break

                        merged, added = apply_sse_event(coordinator.data, event)
                        if merged is not None and merged is not coordinator.data:
                            coordinator.async_set_updated_data(merged)
                        new_status = (event.get("state") or {}).get("Status")
                        cycle_ended = (
                            did is not None
                            and prev_status not in (None, 1, 7, 9)
                            and new_status in (1, 7, 9)
                        )
                        if added or cycle_ended:
                            await coordinator.async_request_refresh()
        except asyncio.CancelledError:
            break
        except Exception as err:
            _LOGGER.debug("Miele Local SSE disconnected (%s), reconnecting in 10s", err)
        await asyncio.sleep(10)


def register_dynamic_device_entities(
    entry: ConfigEntry,
    coordinator: DataUpdateCoordinator,
    async_add_entities: Any,
    build_for_device: Callable[[dict[str, Any]], list[Any]],
) -> None:
    """Create entities for current appliances and any added later at runtime."""
    known_ids: set[int] = set()

    def _check_devices() -> None:
        devices = (coordinator.data or {}).get("devices", [])
        new_entities: list[Any] = []
        for dev in devices:
            did = dev.get("device_id")
            if did is None or did in known_ids:
                continue
            known_ids.add(did)
            new_entities.extend(build_for_device(dev))
        if new_entities:
            async_add_entities(new_entities)

    _check_devices()
    entry.async_on_unload(coordinator.async_add_listener(_check_devices))


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Miele Local config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
