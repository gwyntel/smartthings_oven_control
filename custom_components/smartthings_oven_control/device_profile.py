"""Derive an oven's capabilities from its live SmartThings status.

Samsung ovens differ a lot between models and regions: mode names, valid
temperature ranges, the temperature unit and even which capability is used to
start a cooking cycle. Instead of hardcoding one model, everything here is read
from ``GET /devices/{id}/status``:

* Newer ovens expose ``samsungce.ovenMode`` / ``samsungce.ovenOperatingState``
  plus ``samsungce.kitchenModeSpecification``, which lists, per cavity layout,
  every mode with its temperature and cook-time limits. They are started with
  a batch of ``setOvenMode`` / ``setOvenSetpoint`` / ``setOperationTime`` /
  ``start`` commands.
* Older ovens (e.g. the US ``DA-KS-RANGE-0101X`` range) only expose the
  generic ``ovenMode`` / ``ovenOperatingState`` capabilities and are started
  with a single ``ovenOperatingState.start(mode, time, setpoint)`` command.
  There is no specification to read, so the integration's original static
  tables are used for them.

This module has no Home Assistant dependency so it can be unit tested against
captured status payloads.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

COMMAND_STYLE_SAMSUNGCE = "samsungce"
COMMAND_STYLE_LEGACY = "legacy"

# Legacy ovens: the integration's original static tables (Fahrenheit), used
# only when the device publishes no samsungce.kitchenModeSpecification.
# A ``None`` range means the mode takes no temperature.
LEGACY_TEMPERATURE_RANGES_F: dict[str, tuple[int, int] | None] = {
    "Bake": (175, 550),
    "Broil": None,
    "ConvectionBake": (175, 550),
    "ConvectionRoast": (175, 550),
    "KeepWarm": (95, 550),
    "BreadProof": (95, 550),
    "AirFryer": (350, 500),
    "Dehydrate": (100, 225),
    "SelfClean": None,
    "SteamClean": None,
}
LEGACY_DEFAULT_MODE = "Bake"
LEGACY_DEFAULT_TEMP_F = 350
LEGACY_COOK_TIME = (1, 599, 30)  # min, max, default (minutes)

# Fallback when a samsungce oven publishes supported modes but no spec for one.
GENERIC_TEMPERATURE_RANGES = {
    "C": (30, 250, 180, 5),
    "F": (100, 480, 350, 5),
}
GENERIC_COOK_TIME = (1, 1439, 60)


@dataclass(frozen=True)
class TemperatureSpec:
    """Valid setpoints for one mode, in the profile's temperature unit."""

    minimum: float
    maximum: float
    default: float
    step: float

    def contains(self, value: float) -> bool:
        """Return True if value is a valid setpoint."""
        return self.minimum <= value <= self.maximum


@dataclass(frozen=True)
class ModeSpec:
    """One startable oven mode."""

    name: str
    temperature: TemperatureSpec | None
    cook_time_min: int
    cook_time_max: int
    cook_time_default: int


@dataclass(frozen=True)
class OvenProfile:
    """What the oven's main cavity can do right now."""

    command_style: str
    temperature_unit: str  # "C" or "F"
    modes: dict[str, ModeSpec]
    default_mode: str
    separator_state: str | None = None
    model: str | None = None
    unsupported_modes: tuple[str, ...] = field(default_factory=tuple)

    def mode(self, name: str | None) -> ModeSpec | None:
        """Return the spec for a mode, or None if it can't be started now."""
        return self.modes.get(name) if name else None


def _value(status: dict, component: str, capability: str, attribute: str) -> Any:
    return (
        status.get("components", {})
        .get(component, {})
        .get(capability, {})
        .get(attribute, {})
        .get("value")
    )


def _unit(status: dict, component: str, capability: str, attribute: str) -> str | None:
    return (
        status.get("components", {})
        .get(component, {})
        .get(capability, {})
        .get(attribute, {})
        .get("unit")
    )


def _has_capability(status: dict, capability: str) -> bool:
    main = status.get("components", {}).get("main", {})
    disabled = _value(status, "main", "custom.disabledCapabilities", "disabledCapabilities") or []
    return capability in main and capability not in disabled


def _hms_to_minutes(value: str | None, fallback: int) -> int:
    """Convert "HH:MM:SS" to whole minutes."""
    if not isinstance(value, str):
        return fallback
    try:
        hours, minutes, seconds = (int(part) for part in value.split(":"))
    except ValueError:
        return fallback
    return hours * 60 + minutes + (1 if seconds >= 30 else 0)


def extract_separator_state(status: dict) -> str | None:
    """Return "on"/"off" if the cavity separator is installed/removed, else None."""
    return _value(status, "cavity-01", "custom.ovenCavityStatus", "ovenCavityStatus")


def extract_model(status: dict) -> str | None:
    """Return the SmartThings model identifier (e.g. DA-KS-OVEN-0107X), if reported."""
    return _value(status, "main", "ocf", "vid")


def detect_command_style(status: dict) -> str:
    """Return which command set the oven must be started with."""
    if _has_capability(status, "samsungce.ovenMode") and _has_capability(
        status, "samsungce.ovenOperatingState"
    ):
        return COMMAND_STYLE_SAMSUNGCE
    return COMMAND_STYLE_LEGACY


def _device_temperature_unit(status: dict) -> str | None:
    for capability, attribute in (
        ("ovenSetpoint", "ovenSetpoint"),
        ("temperatureMeasurement", "temperature"),
    ):
        unit = _unit(status, "main", capability, attribute)
        if unit in ("C", "F"):
            return unit
    return None


def _spec_section(status: dict, separator_state: str | None) -> list[dict]:
    """Return the kitchenModeSpecification entries for the main cavity's layout.

    With a cavity separator installed the main component is the upper cavity;
    without one (or on ovens that have no separator at all) it is "single".
    """
    spec = _value(status, "main", "samsungce.kitchenModeSpecification", "specification")
    if not isinstance(spec, dict):
        return []
    section = "upper" if separator_state == "on" else "single"
    entries = spec.get(section) or spec.get("single") or []
    return [entry for entry in entries if isinstance(entry, dict) and "mode" in entry]


def _pick_unit(status: dict, spec_entries: list[dict]) -> str:
    device_unit = _device_temperature_unit(status)
    offered: list[str] = []
    for entry in spec_entries:
        for unit in entry.get("supportedOptions", {}).get("temperature", {}):
            if unit in ("C", "F") and unit not in offered:
                offered.append(unit)
    if device_unit and (not offered or device_unit in offered):
        return device_unit
    if offered:
        return offered[0]
    return "C"


def _build_samsungce_profile(status: dict) -> OvenProfile:
    separator_state = extract_separator_state(status)
    supported = _value(status, "main", "samsungce.ovenMode", "supportedOvenModes") or []
    spec_entries = _spec_section(status, separator_state)
    spec_by_mode = {entry["mode"]: entry for entry in spec_entries}
    unit = _pick_unit(status, spec_entries)

    modes: dict[str, ModeSpec] = {}
    unsupported: list[str] = []
    # Preserve the device's own ordering of modes.
    for name in supported:
        entry = spec_by_mode.get(name)
        if entry is None:
            if spec_by_mode:
                # The spec exists but doesn't cover this mode - don't guess.
                unsupported.append(name)
                continue
            gmin, gmax, gdef, gstep = GENERIC_TEMPERATURE_RANGES[unit]
            modes[name] = ModeSpec(
                name=name,
                temperature=TemperatureSpec(gmin, gmax, gdef, gstep),
                cook_time_min=GENERIC_COOK_TIME[0],
                cook_time_max=GENERIC_COOK_TIME[1],
                cook_time_default=GENERIC_COOK_TIME[2],
            )
            continue

        options = entry.get("supportedOptions", {}) or {}
        temperature = (options.get("temperature") or {}).get(unit)
        # Modes that can't be started (e.g. Autocook: "set" only) or that take
        # no temperature (maintenance cycles such as Drain, Descale,
        # SteamClean) are not offered - the Start button always sends a
        # setpoint.
        if "start" not in entry.get("supportedOperations", []) or not temperature:
            unsupported.append(name)
            continue

        op_time = options.get("operationTime") or {}
        modes[name] = ModeSpec(
            name=name,
            temperature=TemperatureSpec(
                minimum=float(temperature["min"]),
                maximum=float(temperature["max"]),
                default=float(temperature.get("default", temperature["min"])),
                step=float(temperature.get("resolution", 1)),
            ),
            cook_time_min=max(1, _hms_to_minutes(op_time.get("min"), GENERIC_COOK_TIME[0])),
            cook_time_max=_hms_to_minutes(op_time.get("max"), GENERIC_COOK_TIME[1]),
            cook_time_default=_hms_to_minutes(op_time.get("default"), GENERIC_COOK_TIME[2]),
        )

    default_mode = _value(status, "main", "samsungce.kitchenDeviceDefaults", "defaultOvenMode")
    if default_mode not in modes:
        default_mode = next(iter(modes), "")

    return OvenProfile(
        command_style=COMMAND_STYLE_SAMSUNGCE,
        temperature_unit=unit,
        modes=modes,
        default_mode=default_mode,
        separator_state=separator_state,
        model=extract_model(status),
        unsupported_modes=tuple(unsupported),
    )


def _build_legacy_profile(status: dict) -> OvenProfile:
    supported = _value(status, "main", "ovenMode", "supportedOvenModes") or []
    names = [name for name in LEGACY_TEMPERATURE_RANGES_F if not supported or name in supported]
    if not names:
        names = list(LEGACY_TEMPERATURE_RANGES_F)

    min_time, max_time, default_time = LEGACY_COOK_TIME
    modes: dict[str, ModeSpec] = {}
    for name in names:
        temp_range = LEGACY_TEMPERATURE_RANGES_F[name]
        temperature = None
        if temp_range is not None:
            low, high = temp_range
            default = min(max(LEGACY_DEFAULT_TEMP_F, low), high)
            temperature = TemperatureSpec(float(low), float(high), float(default), 5.0)
        modes[name] = ModeSpec(name, temperature, min_time, max_time, default_time)

    default_mode = LEGACY_DEFAULT_MODE if LEGACY_DEFAULT_MODE in modes else names[0]
    return OvenProfile(
        command_style=COMMAND_STYLE_LEGACY,
        temperature_unit="F",
        modes=modes,
        default_mode=default_mode,
        model=extract_model(status),
        unsupported_modes=tuple(m for m in supported if m not in modes),
    )


def build_profile(status: dict | None) -> OvenProfile:
    """Build the oven's current profile from a device status response."""
    status = status or {}
    if detect_command_style(status) == COMMAND_STYLE_SAMSUNGCE:
        profile = _build_samsungce_profile(status)
        if profile.modes:
            return profile
    return _build_legacy_profile(status)


def build_start_commands(
    profile: OvenProfile, mode: str, temperature: float | None, cook_time_minutes: int
) -> list[dict]:
    """Return the SmartThings commands that start a cooking cycle."""
    hours, minutes = divmod(int(cook_time_minutes), 60)

    if profile.command_style == COMMAND_STYLE_LEGACY:
        return [
            {
                "component": "main",
                "capability": "ovenOperatingState",
                "command": "start",
                "arguments": [
                    mode,
                    int(cook_time_minutes) * 60,
                    int(round(temperature)) if temperature is not None else 0,
                ],
            }
        ]

    commands = [
        {
            "component": "main",
            "capability": "samsungce.ovenMode",
            "command": "setOvenMode",
            "arguments": [mode],
        },
    ]
    if temperature is not None:
        commands.append(
            {
                "component": "main",
                "capability": "ovenSetpoint",
                "command": "setOvenSetpoint",
                "arguments": [int(round(temperature))],
            }
        )
    commands += [
        {
            "component": "main",
            "capability": "samsungce.ovenOperatingState",
            "command": "setOperationTime",
            "arguments": [f"{hours:02d}:{minutes:02d}:00"],
        },
        {
            "component": "main",
            "capability": "samsungce.ovenOperatingState",
            "command": "start",
            "arguments": [],
        },
    ]
    return commands
