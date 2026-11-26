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


def test_python_syntax_all_component_files():
    import py_compile

    for py_file in COMP.glob("*.py"):
        py_compile.compile(str(py_file), doraise=True)
    assert sys.version_info >= (3, 11)
