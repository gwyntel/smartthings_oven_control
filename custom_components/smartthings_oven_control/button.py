"""Button entities for SmartThings Oven Control."""
from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api_client import execute_device_commands, get_device_status
from .const import DOMAIN
from .device_profile import build_profile, build_start_commands
from .oven_entity import SmartThingsOvenEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the SmartThings Oven Control button entities."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    device_id = entry_data["device_id"]
    kwargs = {
        "device_id": device_id,
        "friendly_name": entry_data["friendly_name"],
        "config_entry": entry,
        "status_coordinator": entry_data["status_coordinator"],
    }

    start_button = OvenStartButton(**kwargs)
    sync_button = OvenSyncTimeButton(**kwargs)

    # Store the button entities for reference
    entity_storage = hass.data[DOMAIN].setdefault("entities", {})
    entity_storage[f"{device_id}_oven_start"] = start_button
    entity_storage[f"{device_id}_oven_sync_time"] = sync_button

    async_add_entities([start_button, sync_button])


class OvenStartButton(SmartThingsOvenEntity, ButtonEntity):
    """Button entity for starting oven cooking."""

    _attr_translation_key = "oven_start"

    def __init__(self, device_id: str, **kwargs) -> None:
        """Initialize the oven start button."""
        super().__init__(device_id=device_id, **kwargs)
        self._attr_unique_id = f"{device_id}_oven_start"

    async def async_press(self) -> None:
        """Start the oven with the selected mode, temperature and cook time."""
        mode_name = self._entry_data.get("oven_mode")
        temperature = self._entry_data.get("oven_temperature")
        cook_time = self._entry_data.get("oven_cook_time")

        # Re-read the status right before starting: the startable modes depend
        # on the oven's current physical configuration (e.g. a cavity
        # separator), and SmartThings still reports "COMPLETED" for a mode
        # the oven silently ignores, so this is the only reliable check.
        status = await get_device_status(self.hass, self._device_id)
        profile = build_profile(status)
        self.coordinator.profile = profile
        self.coordinator.async_set_updated_data(status)

        mode = profile.mode(mode_name)
        if not profile.modes:
            raise HomeAssistantError(
                "The oven currently reports no modes that can be started remotely"
            )
        if mode is None:
            separator_note = {
                "on": " (the cavity separator is installed)",
                "off": " (the cavity separator is removed)",
            }.get(profile.separator_state, "")
            raise HomeAssistantError(
                f"Oven mode '{mode_name}' can't be started right now{separator_note}. "
                f"Available modes: {', '.join(profile.modes)}"
            )
        if mode.temperature is not None and (
            temperature is None or not mode.temperature.contains(temperature)
        ):
            raise HomeAssistantError(
                f"Temperature {temperature} is outside {mode.temperature.minimum}-"
                f"{mode.temperature.maximum}°{profile.temperature_unit} for mode {mode.name}"
            )
        if cook_time is None or not mode.cook_time_min <= cook_time <= mode.cook_time_max:
            raise HomeAssistantError(
                f"Cook time {cook_time} min is outside {mode.cook_time_min}-"
                f"{mode.cook_time_max} min for mode {mode.name}"
            )

        commands = build_start_commands(
            profile,
            mode.name,
            temperature if mode.temperature is not None else None,
            int(cook_time),
        )
        await execute_device_commands(self.hass, self._device_id, commands)

        _LOGGER.info(
            "Oven started (%s commands): mode %s, %s°%s, %s min",
            profile.command_style, mode.name, temperature,
            profile.temperature_unit, cook_time,
        )


class OvenSyncTimeButton(SmartThingsOvenEntity, ButtonEntity):
    """Button entity for syncing oven time."""

    _attr_translation_key = "oven_sync_time"

    def __init__(self, device_id: str, **kwargs) -> None:
        """Initialize the oven sync time button."""
        super().__init__(device_id=device_id, **kwargs)
        self._attr_unique_id = f"{device_id}_oven_sync_time"

    async def async_press(self) -> None:
        """Sync oven time with HA time."""
        current_time = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
        await execute_device_commands(
            self.hass,
            self._device_id,
            [{
                "component": "main",
                "capability": "execute",
                "command": "execute",
                "arguments": ["/configuration/vs/0", {"x.com.samsung.da.currentTime": current_time}],
            }],
        )
        _LOGGER.info("Oven time synced to: %s", current_time)
