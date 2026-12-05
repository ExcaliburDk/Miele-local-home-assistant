"""Tests for miele-local-homeassistant helper logic, SSE merging, and JSON schemas."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "miele_local"


def _load_const():
    spec = importlib.util.spec_from_file_location("miele_local_const", COMP / "const.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_enum_formatting_and_state_classification():
    const = _load_const()
    assert const.format_enum_label("DrainSpin") == "Drain Spin"
    assert const.format_enum_label("WashingMachineSpin", strip_prefix=True) == "Spin"
    assert const.format_enum_label("EndedSuccessfully") == "Finished"
    assert const.format_enum_label("NotUsed") is None

    off_state = {"Status": 1, "DeepSleep": False}
    sleep_state = {"Status": 1, "DeepSleep": True}
    running_state = {"Status": 5, "DeepSleep": False}

    assert const.is_appliance_idle_or_off(off_state) is True
    assert const.is_appliance_idle_or_off(sleep_state) is True
    assert const.is_program_active_or_queued(off_state) is False
    assert const.is_program_active_or_queued(running_state) is True


def test_json_manifests_and_translations_match():
    manifest = json.loads((COMP / "manifest.json").read_text(encoding="utf-8"))
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    strings = json.loads((COMP / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((COMP / "translations" / "en.json").read_text(encoding="utf-8"))
    da = json.loads((COMP / "translations" / "da.json").read_text(encoding="utf-8"))

    assert manifest["domain"] == "miele_local"
    assert manifest["iot_class"] == "local_push"
    assert manifest["config_flow"] is True
    assert hacs["name"] == "Miele Local"
    assert strings == en
    assert set(da["entity"].keys()) == set(en["entity"].keys())
    for platform, keys in en["entity"].items():
        assert set(da["entity"][platform].keys()) == set(keys.keys())

    for key in ("total_runs", "energy_logged", "water_logged"):
        assert key in en["entity"]["sensor"]
        assert key in da["entity"]["sensor"]
    assert "communication_error" in en["entity"]["binary_sensor"]
    assert "communication_error" in da["entity"]["binary_sensor"]


def _load_init_module(monkeypatch):
    """Load custom_components.miele_local.__init__ with lightweight HA stubs."""
    import types

    def _ensure_pkg(name: str, path: Path | None = None):
        mod = types.ModuleType(name)
        if path is not None:
            mod.__path__ = [str(path)]
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    for ha_mod in (
        "homeassistant",
        "homeassistant.config_entries",
        "homeassistant.core",
        "homeassistant.helpers",
        "homeassistant.helpers.aiohttp_client",
        "homeassistant.helpers.update_coordinator",
    ):
        if ha_mod not in sys.modules:
            _ensure_pkg(ha_mod)

    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules["homeassistant.core"].HomeAssistant = object
    sys.modules["homeassistant.helpers.aiohttp_client"].async_get_clientsession = lambda hass: None
    coord_mod = sys.modules["homeassistant.helpers.update_coordinator"]
    coord_mod.DataUpdateCoordinator = object
    coord_mod.UpdateFailed = Exception

    if "aiohttp" not in sys.modules:
        aiohttp_mod = _ensure_pkg("aiohttp")
        aiohttp_mod.ClientTimeout = lambda **kwargs: kwargs

    _ensure_pkg("custom_components", ROOT / "custom_components")
    pkg = _ensure_pkg("custom_components.miele_local", COMP)

    const_spec = importlib.util.spec_from_file_location("custom_components.miele_local.const", COMP / "const.py")
    const_mod = importlib.util.module_from_spec(const_spec)
    assert const_spec and const_spec.loader
    monkeypatch.setitem(sys.modules, "custom_components.miele_local.const", const_mod)
    const_spec.loader.exec_module(const_mod)
    pkg.const = const_mod

    init_spec = importlib.util.spec_from_file_location("custom_components.miele_local", COMP / "__init__.py")
    init_mod = importlib.util.module_from_spec(init_spec)
    assert init_spec and init_spec.loader
    monkeypatch.setitem(sys.modules, "custom_components.miele_local", init_mod)
    init_spec.loader.exec_module(init_mod)
    return init_mod


def test_apply_sse_event_updates_last_seen_and_preserves_statistics(monkeypatch):
    init_mod = _load_init_module(monkeypatch)
    current = {
        "devices": [
            {
                "device_id": 2,
                "name": "WSF363",
                "last_error": "HTTP 404",
                "last_seen": "2026-11-28T05:00:00+00:00",
                "state": {"Status": 1},
            }
        ],
        "status": {"version": "1.2.1"},
        "statistics": {2: {"total_runs": 4, "total_energy_kwh": 2.4, "total_water_litres": 51.9}},
    }

    event = {
        "type": "device_update",
        "device_id": 2,
        "timestamp": 1700000000.0,
        "state": {"Status": 5, "RemainingMinutes": 42},
    }
    updated, added = init_mod.apply_sse_event(current, event)
    assert added is False
    assert updated is not None
    dev = updated["devices"][0]
    assert dev["last_error"] is None
    assert dev["state"]["Status"] == 5
    assert dev["last_seen"] == "2023-11-14T22:13:20+00:00"
    assert updated["statistics"] == current["statistics"]

    new_dev_event = {
        "type": "device_update",
        "timestamp": 1700000100.0,
        "device": {"device_id": 3, "name": "Dryer", "state": {"Status": 1}},
    }
    updated2, added2 = init_mod.apply_sse_event(updated, new_dev_event)
    assert added2 is True
    assert updated2 is not None
    assert len(updated2["devices"]) == 2
    assert updated2["devices"][1]["last_seen"] == "2023-11-14T22:15:00+00:00"
    assert updated2["statistics"] == current["statistics"]


def test_python_syntax_all_component_files():
    import py_compile

    for py_file in COMP.glob("*.py"):
        py_compile.compile(str(py_file), doraise=True)
    assert sys.version_info >= (3, 11)


def test_brand_assets_valid_png_and_dimensions():
    import struct

    brand_dir = COMP / "brand"
    expected_icons = {
        "icon.png": (256, 256),
        "icon@2x.png": (512, 512),
    }
    for fname, (exp_w, exp_h) in expected_icons.items():
        data = (brand_dir / fname).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", data[16:24])
        assert (w, h) == (exp_w, exp_h)

    for fname, min_h, max_h in (
        ("logo.png", 128, 256),
        ("logo@2x.png", 256, 512),
        ("dark_logo.png", 128, 256),
        ("dark_logo@2x.png", 256, 512),
    ):
        data = (brand_dir / fname).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", data[16:24])
        assert min_h <= h <= max_h
        assert w > h
