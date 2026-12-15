"""SmartThings Oven Control integration."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.device_registry import DeviceInfo, async_get as async_get_dev_reg

from .const import DOMAIN
from .coordinator import OvenStatusCoordinator
from .oven_entity import apply_mode
from .token_utils import async_get_access_token

_LOGGER = logging.getLogger(__name__)

# Define platforms that this integration provides
PLATFORMS = [Platform.SELECT, Platform.NUMBER, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up SmartThings Oven Control from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    
    # Verify we can obtain a SmartThings token before setting up entities.
    # The token itself is deliberately not cached here: SmartThings access
    # tokens expire after roughly 24 hours, so it is resolved (and refreshed
    # when needed) at request time instead.
    if not await async_get_access_token(hass):
        raise ConfigEntryNotReady(
            "Unable to obtain a SmartThings access token. Make sure the "
            "SmartThings integration is set up and authenticated."
        )

    device_id = entry.data["device_id"]

    status_coordinator = OvenStatusCoordinator(hass, device_id)
    await status_coordinator.async_config_entry_first_refresh()

    # Settings shared by the select/number/button entities, seeded from the
    # oven's own defaults.
    entry_data = {
        "device_id": device_id,
        "friendly_name": entry.data.get("friendly_name", "Oven"),
        "oven_mode": None,
        "oven_temperature": None,
        "oven_cook_time": None,
        "status_coordinator": status_coordinator,
    }
    hass.data[DOMAIN][entry.entry_id] = entry_data

    @callback
    def _async_sync_selected_mode() -> None:
        """Fall back to the default mode when the selected one disappears.

        The startable modes change with the oven's physical configuration
        (e.g. a cavity separator), so a previously selected mode can vanish.
        Registered before the entities' listeners so they see the result.
        """
        profile = status_coordinator.profile
        if profile.mode(entry_data["oven_mode"]) is not None:
            return
        default = profile.mode(profile.default_mode)
        if default is None:
            return
        if entry_data["oven_mode"] is not None:
            _LOGGER.warning(
                "Oven mode '%s' is no longer available; switching to '%s'",
                entry_data["oven_mode"], default.name,
            )
        apply_mode(entry_data, default)

    _async_sync_selected_mode()
    entry.async_on_unload(status_coordinator.async_add_listener(_async_sync_selected_mode))

    # Create device in device registry
    device_registry = async_get_dev_reg(hass)
    device_info = DeviceInfo(
        identifiers={(DOMAIN, entry.data["device_id"])},
        name=entry.data.get("friendly_name", "Oven"),
        manufacturer="Samsung",
        model=status_coordinator.profile.model or "Samsung Oven",
        suggested_area="Kitchen",
        configuration_url=f"https://account.smartthings.com/devices/{entry.data['device_id']}",
    )
    
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        **device_info
    )
    
    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    
    return unload_ok
