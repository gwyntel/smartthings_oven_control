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


# Status payloads come from many models and firmware versions, so every read
# below tolerates missing, null or wrongly typed values: a malformed entry is
# skipped or replaced by a safe fallback instead of raising.


def _dig(data: Any, *keys: str) -> Any:
    """Follow nested dict keys, returning None as soon as a level isn't a dict."""
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    """Return value as a float, or None if it isn't a finite number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if value == value and value not in (float("inf"), float("-inf")) else None


def _value(status: dict, component: str, capability: str, attribute: str) -> Any:
    return _dig(status, "components", component, capability, attribute, "value")


def _unit(status: dict, component: str, capability: str, attribute: str) -> str | None:
    return _dig(status, "components", component, capability, attribute, "unit")


def _has_capability(status: dict, capability: str) -> bool:
    main = _as_dict(_dig(status, "components", "main"))
    disabled = _as_list(_value(status, "main", "custom.disabledCapabilities", "disabledCapabilities"))
    return capability in main and capability not in disabled


def _hms_to_minutes(value: Any) -> int | None:
    """Convert "HH:MM:SS" to whole minutes, or None if it can't be parsed."""
    if not isinstance(value, str):
        return None
    try:
        hours, minutes, seconds = (int(part) for part in value.split(":"))
    except ValueError:
        return None
    if min(hours, minutes, seconds) < 0:
        return None
    return hours * 60 + minutes + (1 if seconds >= 30 else 0)


def extract_separator_state(status: dict) -> str | None:
    """Return "on"/"off" if the cavity separator is installed/removed, else None."""
    state = _value(status, "cavity-01", "custom.ovenCavityStatus", "ovenCavityStatus")
    return state if state in ("on", "off") else None


def extract_model(status: dict) -> str | None:
    """Return the SmartThings model identifier (e.g. DA-KS-OVEN-0107X), if reported."""
    model = _value(status, "main", "ocf", "vid")
    return model if isinstance(model, str) and model else None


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


def _supported_modes(status: dict, capability: str) -> list[str]:
    modes = _as_list(_value(status, "main", capability, "supportedOvenModes"))
    return list(dict.fromkeys(mode for mode in modes if isinstance(mode, str) and mode))


def _spec_section(status: dict, separator_state: str | None) -> list[dict]:
    """Return the kitchenModeSpecification entries for the main cavity's layout.

    With a cavity separator installed the main component is the upper cavity;
    without one (or on ovens that have no separator at all) it is "single".
    """
    spec = _as_dict(_value(status, "main", "samsungce.kitchenModeSpecification", "specification"))
    section = "upper" if separator_state == "on" else "single"
    entries = _as_list(spec.get(section)) or _as_list(spec.get("single"))
    return [
        entry for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("mode"), str)
    ]


def _temperature_options(entry: dict) -> dict:
    return _as_dict(_as_dict(entry.get("supportedOptions")).get("temperature"))


def _pick_unit(status: dict, spec_entries: list[dict]) -> str:
    device_unit = _device_temperature_unit(status)
    offered: list[str] = []
    for entry in spec_entries:
        for unit in _temperature_options(entry):
            if unit in ("C", "F") and unit not in offered:
                offered.append(unit)
    if device_unit and (not offered or device_unit in offered):
        return device_unit
    if offered:
        return offered[0]
    return "C"


def _parse_temperature(raw: Any) -> TemperatureSpec | None:
    """Parse one unit's temperature option; None if it is unusable."""
    raw = _as_dict(raw)
    minimum, maximum = _number(raw.get("min")), _number(raw.get("max"))
    if minimum is None or maximum is None or minimum > maximum:
        return None
    step = _number(raw.get("resolution"))
    if step is None or step <= 0:
        step = 1.0
    default = _number(raw.get("default"))
    if default is None:
        default = minimum
    return TemperatureSpec(minimum, maximum, min(max(default, minimum), maximum), step)


def _parse_cook_time(raw: Any) -> tuple[int, int, int]:
    """Parse the operationTime option, falling back to generic limits if invalid."""
    raw = _as_dict(raw)
    minimum = _hms_to_minutes(raw.get("min"))
    maximum = _hms_to_minutes(raw.get("max"))
    minimum = max(1, minimum if minimum is not None else GENERIC_COOK_TIME[0])
    if maximum is None or maximum < minimum:
        minimum, maximum = GENERIC_COOK_TIME[0], GENERIC_COOK_TIME[1]
    default = _hms_to_minutes(raw.get("default"))
    if default is None:
        default = GENERIC_COOK_TIME[2]
    return minimum, maximum, min(max(default, minimum), maximum)


def _build_samsungce_profile(status: dict) -> OvenProfile:
    separator_state = extract_separator_state(status)
    supported = _supported_modes(status, "samsungce.ovenMode")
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
                temperature=TemperatureSpec(float(gmin), float(gmax), float(gdef), float(gstep)),
                cook_time_min=GENERIC_COOK_TIME[0],
                cook_time_max=GENERIC_COOK_TIME[1],
                cook_time_default=GENERIC_COOK_TIME[2],
            )
            continue

        # Modes that can't be started (e.g. Autocook: "set" only) or that take
        # no usable temperature (maintenance cycles such as Drain, Descale,
        # SteamClean, or a malformed range) are not offered - the Start button
        # always sends a setpoint.
        temperature = _parse_temperature(_temperature_options(entry).get(unit))
        if "start" not in _as_list(entry.get("supportedOperations")) or temperature is None:
            unsupported.append(name)
            continue

        cook_min, cook_max, cook_default = _parse_cook_time(
            _as_dict(entry.get("supportedOptions")).get("operationTime")
        )
        modes[name] = ModeSpec(name, temperature, cook_min, cook_max, cook_default)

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
    supported = _supported_modes(status, "ovenMode")
    # Only when the oven reports no modes at all is the full static table
    # offered (the integration's original behaviour). If it does report modes,
    # only the ones we know how to drive are offered - possibly none.
    names = [name for name in LEGACY_TEMPERATURE_RANGES_F if not supported or name in supported]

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

    default_mode = LEGACY_DEFAULT_MODE if LEGACY_DEFAULT_MODE in modes else next(iter(modes), "")
    return OvenProfile(
        command_style=COMMAND_STYLE_LEGACY,
        temperature_unit="F",
        modes=modes,
        default_mode=default_mode,
        model=extract_model(status),
        unsupported_modes=tuple(m for m in supported if m not in modes),
    )


def build_profile(status: dict | None) -> OvenProfile:
    """Build the oven's current profile from a device status response.

    The profile may have no modes (e.g. a samsungce oven reporting nothing
    startable); entities then offer nothing and Start raises a clear error,
    rather than guessing modes or a command set the oven didn't report.
    """
    status = status if isinstance(status, dict) else {}
    if detect_command_style(status) == COMMAND_STYLE_SAMSUNGCE:
        return _build_samsungce_profile(status)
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
