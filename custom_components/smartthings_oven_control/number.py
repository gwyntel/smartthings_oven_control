"""Number entities for SmartThings Oven Control."""
from __future__ import annotations

import logging

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .oven_entity import SmartThingsOvenEntity

_LOGGER = logging.getLogger(__name__)

_UNITS = {"C": UnitOfTemperature.CELSIUS, "F": UnitOfTemperature.FAHRENHEIT}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the SmartThings Oven Control number entities."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    kwargs = {
        "device_id": entry_data["device_id"],
        "friendly_name": entry_data["friendly_name"],
        "config_entry": entry,
        "status_coordinator": entry_data["status_coordinator"],
    }
    async_add_entities([OvenTemperatureNumber(**kwargs), OvenCookTimeNumber(**kwargs)])


class OvenTemperatureNumber(SmartThingsOvenEntity, NumberEntity):
    """Oven setpoint, limited to the selected mode's valid range.

    The unit is the oven's own; Home Assistant converts it for display if the
    user's unit system differs.
    """

    _attr_translation_key = "oven_temperature"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_mode = NumberMode.BOX

    def __init__(self, device_id: str, **kwargs) -> None:
        """Initialize the oven temperature number."""
        super().__init__(device_id=device_id, **kwargs)
        self._attr_unique_id = f"{device_id}_oven_temperature"

    @property
    def available(self) -> bool:
        """Unavailable when the selected mode takes no temperature."""
        mode = self._selected_mode
        return super().available and mode is not None and mode.temperature is not None

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the oven's temperature unit."""
        return _UNITS[self._profile.temperature_unit]

    @property
    def native_min_value(self) -> float:
        mode = self._selected_mode
        return mode.temperature.minimum if mode and mode.temperature else 0.0

    @property
    def native_max_value(self) -> float:
        mode = self._selected_mode
        return mode.temperature.maximum if mode and mode.temperature else 0.0

    @property
    def native_step(self) -> float:
        mode = self._selected_mode
        return mode.temperature.step if mode and mode.temperature else 1.0

    @property
    def native_value(self) -> float | None:
        """Return the stored setpoint."""
        return self._entry_data.get("oven_temperature")

    async def async_set_native_value(self, value: float) -> None:
        """Store a new setpoint for the next Start Cooking press."""
        mode = self._selected_mode
        if mode is None or mode.temperature is None:
            raise ServiceValidationError("The selected oven mode takes no temperature")
        # Snap to the mode's step so the stored value is exactly what Start sends.
        spec = mode.temperature
        value = round(spec.minimum + round((value - spec.minimum) / spec.step) * spec.step, 6)
        if not mode.temperature.contains(value):
            raise ServiceValidationError(
                f"{value} is outside {mode.temperature.minimum}-{mode.temperature.maximum}"
                f"°{self._profile.temperature_unit} for mode {mode.name}"
            )
        self._entry_data["oven_temperature"] = value
        self.async_write_ha_state()
        _LOGGER.debug(
            "Oven temperature set to %s°%s for mode %s",
            value, self._profile.temperature_unit, mode.name,
        )


class OvenCookTimeNumber(SmartThingsOvenEntity, NumberEntity):
    """Cook time in minutes, limited to the selected mode's valid range."""

    _attr_translation_key = "oven_cook_time"
    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_native_step = 1.0
    _attr_mode = NumberMode.BOX

    def __init__(self, device_id: str, **kwargs) -> None:
        """Initialize the oven cook time number."""
        super().__init__(device_id=device_id, **kwargs)
        self._attr_unique_id = f"{device_id}_oven_cook_time"

    @property
    def available(self) -> bool:
        return super().available and self._selected_mode is not None

    @property
    def native_min_value(self) -> float:
        mode = self._selected_mode
        return float(mode.cook_time_min) if mode else 1.0

    @property
    def native_max_value(self) -> float:
        mode = self._selected_mode
        return float(mode.cook_time_max) if mode else 1.0

    @property
    def native_value(self) -> float | None:
        """Return the stored cook time."""
        return self._entry_data.get("oven_cook_time")

    async def async_set_native_value(self, value: float) -> None:
        """Store a new cook time for the next Start Cooking press."""
        mode = self._selected_mode
        if mode is None:
            raise ServiceValidationError("No oven mode is selected")
        # Start sends whole minutes; store exactly that.
        value = float(round(value))
        if not mode.cook_time_min <= value <= mode.cook_time_max:
            raise ServiceValidationError(
                f"{value} min is outside {mode.cook_time_min}-{mode.cook_time_max} min "
                f"for mode {mode.name}"
            )
        self._entry_data["oven_cook_time"] = value
        self.async_write_ha_state()
        _LOGGER.debug("Cook time set to %s minutes", value)
