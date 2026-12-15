"""Select entity for SmartThings Oven Control."""
from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .oven_entity import SmartThingsOvenEntity, apply_mode

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the SmartThings Oven Control select entities."""
    entry_data = hass.data[DOMAIN][entry.entry_id]

    async_add_entities([
        OvenModeSelect(
            device_id=entry_data["device_id"],
            friendly_name=entry_data["friendly_name"],
            config_entry=entry,
            status_coordinator=entry_data["status_coordinator"],
        )
    ])


class OvenModeSelect(SmartThingsOvenEntity, SelectEntity):
    """Select entity for oven mode.

    Options are the modes the oven reports as startable right now, which can
    change with its physical configuration (e.g. a cavity separator).
    """

    _attr_translation_key = "oven_mode"

    def __init__(self, device_id: str, **kwargs) -> None:
        """Initialize the oven mode select."""
        super().__init__(device_id=device_id, **kwargs)
        self._attr_unique_id = f"{device_id}_oven_mode"

    @property
    def options(self) -> list[str]:
        """Return the currently startable modes."""
        return list(self._profile.modes)

    @property
    def current_option(self) -> str | None:
        """Return the selected mode."""
        mode = self._selected_mode
        return mode.name if mode else None

    async def async_select_option(self, option: str) -> None:
        """Select a mode, keeping the setpoint and cook time if the mode accepts them."""
        mode = self._profile.mode(option)
        if mode is None:
            raise ServiceValidationError(
                f"Oven mode '{option}' is not available right now "
                f"(available: {', '.join(self.options)})"
            )
        apply_mode(self._entry_data, mode)
        _LOGGER.debug("Oven mode set to: %s", option)
        # Let the number entities pick up the new mode's limits.
        self.coordinator.async_update_listeners()
