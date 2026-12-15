"""Tests for device_profile, run against sanitised captured status payloads.

device_profile has no Home Assistant dependency, so it is loaded straight from
its file (importing the package would pull in Home Assistant):

    pip install pytest && pytest tests
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"

_spec = importlib.util.spec_from_file_location(
    "device_profile",
    ROOT / "custom_components" / "smartthings_oven_control" / "device_profile.py",
)
dp = importlib.util.module_from_spec(_spec)
sys.modules["device_profile"] = dp
_spec.loader.exec_module(dp)


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def separator_installed() -> dict:
    return load("samsungce_separator_installed.json")


@pytest.fixture
def separator_removed() -> dict:
    return load("samsungce_separator_removed.json")


@pytest.fixture
def legacy_range() -> dict:
    return load("legacy_range.json")


def spec_entries(status: dict, section: str) -> list[dict]:
    return status["components"]["main"]["samsungce.kitchenModeSpecification"][
        "specification"]["value"][section]


# --- samsungce ovens -------------------------------------------------------


def test_separator_installed_uses_upper_cavity(separator_installed):
    profile = dp.build_profile(separator_installed)

    assert profile.command_style == dp.COMMAND_STYLE_SAMSUNGCE
    assert profile.temperature_unit == "C"
    assert profile.separator_state == "on"
    assert profile.model == "DA-KS-OVEN-0107X"
    assert list(profile.modes) == ["AirFry", "Convection", "TopConvection", "LargeGrill"]
    assert profile.unsupported_modes == ("Autocook",)
    assert profile.default_mode == "Convection"

    air_fry = profile.modes["AirFry"]
    assert (air_fry.temperature.minimum, air_fry.temperature.maximum) == (150, 250)
    assert (air_fry.temperature.default, air_fry.temperature.step) == (220, 5)
    assert (air_fry.cook_time_min, air_fry.cook_time_max, air_fry.cook_time_default) == (1, 1439, 60)
    # Same mode name, different range than in the single-cavity layout.
    assert profile.modes["LargeGrill"].temperature.minimum == 40


def test_separator_removed_uses_single_cavity(separator_removed):
    profile = dp.build_profile(separator_removed)

    assert profile.separator_state == "off"
    assert len(profile.modes) == 17
    assert "AirFry" not in profile.modes
    assert set(profile.unsupported_modes) == {"Autocook", "SteamClean", "Drain", "Descale"}
    assert profile.modes["LargeGrill"].temperature.minimum == 100
    assert profile.modes["AirSousvide"].temperature.step == 1


def test_samsungce_start_commands(separator_installed):
    profile = dp.build_profile(separator_installed)

    commands = dp.build_start_commands(profile, "AirFry", 220, 20)

    assert [(c["capability"], c["command"], c["arguments"]) for c in commands] == [
        ("samsungce.ovenMode", "setOvenMode", ["AirFry"]),
        ("ovenSetpoint", "setOvenSetpoint", [220]),
        ("samsungce.ovenOperatingState", "setOperationTime", ["00:20:00"]),
        ("samsungce.ovenOperatingState", "start", []),
    ]
    assert all(c["component"] == "main" for c in commands)


def test_operation_time_over_an_hour(separator_installed):
    profile = dp.build_profile(separator_installed)

    commands = dp.build_start_commands(profile, "Convection", 180, 135)

    assert commands[2]["arguments"] == ["02:15:00"]


@pytest.mark.parametrize("supported", [[], None, ["Autocook"]])
def test_samsungce_without_startable_modes_stays_samsungce(separator_installed, supported):
    """Must not fall back to the legacy US-range modes and command."""
    status = copy.deepcopy(separator_installed)
    status["components"]["main"]["samsungce.ovenMode"]["supportedOvenModes"]["value"] = supported

    profile = dp.build_profile(status)

    assert profile.command_style == dp.COMMAND_STYLE_SAMSUNGCE
    assert profile.modes == {}
    assert profile.default_mode == ""


def test_samsungce_without_spec_uses_generic_ranges():
    status = {"components": {"main": {
        "samsungce.ovenMode": {"supportedOvenModes": {"value": ["Convection"]}},
        "samsungce.ovenOperatingState": {},
        "temperatureMeasurement": {"temperature": {"value": 0, "unit": "F"}},
    }}}

    profile = dp.build_profile(status)

    assert profile.command_style == dp.COMMAND_STYLE_SAMSUNGCE
    assert profile.temperature_unit == "F"
    assert profile.modes["Convection"].temperature.maximum == 480


def test_disabled_samsungce_capability_falls_back_to_legacy(separator_installed):
    status = copy.deepcopy(separator_installed)
    status["components"]["main"]["custom.disabledCapabilities"]["disabledCapabilities"][
        "value"] = ["samsungce.ovenOperatingState"]

    assert dp.detect_command_style(status) == dp.COMMAND_STYLE_LEGACY


# --- legacy ovens ----------------------------------------------------------


def test_legacy_range(legacy_range):
    profile = dp.build_profile(legacy_range)

    assert profile.command_style == dp.COMMAND_STYLE_LEGACY
    assert profile.temperature_unit == "F"
    assert list(profile.modes) == ["Bake", "Broil", "ConvectionBake"]
    assert profile.unsupported_modes == ("Others",)
    assert profile.default_mode == "Bake"
    assert profile.modes["Broil"].temperature is None

    commands = dp.build_start_commands(profile, "Bake", 350, 30)
    assert commands == [{
        "component": "main",
        "capability": "ovenOperatingState",
        "command": "start",
        "arguments": ["Bake", 1800, 350],
    }]


def test_legacy_without_reported_modes_offers_static_table():
    profile = dp.build_profile({"components": {"main": {"ovenOperatingState": {}}}})

    assert list(profile.modes) == list(dp.LEGACY_TEMPERATURE_RANGES_F)


def test_legacy_with_only_unknown_modes_offers_nothing(legacy_range):
    status = copy.deepcopy(legacy_range)
    status["components"]["main"]["ovenMode"]["supportedOvenModes"]["value"] = [
        "Conventional", "FanGrill"]

    profile = dp.build_profile(status)

    assert profile.modes == {}
    assert profile.default_mode == ""


# --- malformed payloads ----------------------------------------------------


@pytest.mark.parametrize("status", [
    None,
    {},
    {"components": None},
    {"components": {"main": None}},
    {"components": {"main": {"samsungce.ovenMode": None, "samsungce.ovenOperatingState": None}}},
    {"components": {"main": {"ovenMode": {"supportedOvenModes": None}}}},
    {"components": {"main": {"ovenMode": {"supportedOvenModes": {"value": "Bake"}}}}},
])
def test_malformed_status_does_not_raise(status):
    dp.build_profile(status)


def test_malformed_spec_entries_are_skipped(separator_installed):
    status = copy.deepcopy(separator_installed)
    entries = spec_entries(status, "upper")
    by_mode = {e["mode"]: e for e in entries}
    by_mode["AirFry"]["supportedOptions"] = None
    del by_mode["Convection"]["supportedOptions"]["temperature"]["C"]["max"]
    by_mode["TopConvection"]["supportedOperations"] = None
    entries.append("not a dict")

    profile = dp.build_profile(status)

    assert list(profile.modes) == ["LargeGrill"]
    assert set(profile.unsupported_modes) >= {"AirFry", "Convection", "TopConvection"}


def test_spec_values_are_sanity_clamped(separator_installed):
    status = copy.deepcopy(separator_installed)
    air_fry = next(e for e in spec_entries(status, "upper") if e["mode"] == "AirFry")
    air_fry["supportedOptions"]["temperature"]["C"].update(default=999, resolution=0)
    air_fry["supportedOptions"]["operationTime"].update(max="00:00:00", default="99:00:00")

    mode = dp.build_profile(status).modes["AirFry"]

    assert mode.temperature.default == mode.temperature.maximum == 250
    assert mode.temperature.step == 1
    assert mode.cook_time_min <= mode.cook_time_default <= mode.cook_time_max
    assert mode.cook_time_max >= mode.cook_time_min


def test_inverted_temperature_range_skips_mode(separator_installed):
    status = copy.deepcopy(separator_installed)
    air_fry = next(e for e in spec_entries(status, "upper") if e["mode"] == "AirFry")
    air_fry["supportedOptions"]["temperature"]["C"].update(min=300, max=100)

    profile = dp.build_profile(status)

    assert "AirFry" not in profile.modes
    assert "AirFry" in profile.unsupported_modes
