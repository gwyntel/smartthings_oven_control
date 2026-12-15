"""Base entity class for SmartThings Oven Control."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import OvenStatusCoordinator
from .device_profile import ModeSpec, OvenProfile


class SmartThingsOvenEntity(CoordinatorEntity[OvenStatusCoordinator]):
    """Base entity class for SmartThings Oven Control."""

    _attr_has_entity_name = True

    def __init__(
        self,
        device_id: str,
        friendly_name: str,
        config_entry: ConfigEntry,
        status_coordinator: OvenStatusCoordinator,
    ) -> None:
        """Initialize the base oven entity."""
        super().__init__(status_coordinator)
        self._device_id = device_id
        self._friendly_name = friendly_name
        self._config_entry = config_entry

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
        )

    @property
    def _entry_data(self) -> dict[str, Any]:
        """Settings shared between the select, number and button entities."""
        return self.hass.data[DOMAIN][self._config_entry.entry_id]

    @property
    def _profile(self) -> OvenProfile:
        return self.coordinator.profile

    @property
    def _selected_mode(self) -> ModeSpec | None:
        return self._profile.mode(self._entry_data.get("oven_mode"))


def apply_mode(entry_data: dict[str, Any], mode: ModeSpec) -> None:
    """Select a mode and bring the stored setpoint and cook time in line with it.

    Values the user already set are kept whenever the new mode accepts them,
    so the order in which an automation sets mode, temperature and cook time
    doesn't matter:

    * temperature: kept if it is within the new mode's range, otherwise reset
      to that mode's default. Modes without a temperature leave it untouched
      (it is simply not sent), so it survives switching back.
    * cook time: kept if valid, otherwise clamped to the mode's limits.

    Re-selecting the current mode therefore changes nothing.
    """
    entry_data["oven_mode"] = mode.name

    if mode.temperature is not None:
        temperature = entry_data.get("oven_temperature")
        if temperature is None or not mode.temperature.contains(temperature):
            entry_data["oven_temperature"] = mode.temperature.default

    cook_time = entry_data.get("oven_cook_time")
    if cook_time is None:
        cook_time = mode.cook_time_default
    entry_data["oven_cook_time"] = float(
        min(max(cook_time, mode.cook_time_min), mode.cook_time_max)
    )
