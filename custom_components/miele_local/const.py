"""Constants and formatting helpers for the Miele Local integration."""

from __future__ import annotations

import re
from typing import Any

DOMAIN = "miele_local"

CONF_IP_ADDRESS = "ip_address"
CONF_PORT = "port"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_API_KEY = "api_key"

DEFAULT_PORT = 5001
DEFAULT_UPDATE_INTERVAL = 60

PLATFORMS = ["sensor", "binary_sensor", "button"]
MANUFACTURER = "Miele"

ACTIVE_OR_QUEUED_STATUSES = {3, 4, 5, 6, 11, 13, 14, 15}
RUNNING_STATUSES = {5, 11, 13, 14, 15}
OFF_OR_IDLE_STATUSES = {0, 1, 10, 144}
FAILURE_STATUSES = {8, 9}


def format_enum_label(value: Any, strip_prefix: bool = False) -> str | None:
    """Convert Miele PascalCase enum names into clean human-readable labels."""
    if not value:
        return None
    text = str(value).strip()
    if not text or text in {"NotSelected", "NoProgram", "NotUsed", "Unknown"}:
        return None
    if strip_prefix:
        text = re.sub(r"^(WashingMachine|TumbleDryer|Dishwasher|Oven)", "", text)
    if text == "EndedSuccessfully":
        return "Finished"
    if text == "WaitingToStart":
        return "Waiting to Start"
    return re.sub(r"([A-Za-z])(\d)", r"\1 \2", re.sub(r"([a-z])([A-Z])", r"\1 \2", text)).strip()


def is_appliance_idle_or_off(state: dict[str, Any] | None) -> bool:
    """Return True when the appliance is Off, Idle, or in Deep Sleep."""
    if not state:
        return True
    if state.get("DeepSleep"):
        return True
    return state.get("Status") in OFF_OR_IDLE_STATUSES


def is_program_active_or_queued(state: dict[str, Any] | None) -> bool:
    """Return True when a program is actively running, paused, programmed, or waiting."""
    if not state or state.get("DeepSleep"):
        return False
    return state.get("Status") in ACTIVE_OR_QUEUED_STATUSES
