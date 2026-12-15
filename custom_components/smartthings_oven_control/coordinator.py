"""Data update coordinator for SmartThings Oven Control."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api_client import SmartThingsApiError, SmartThingsAuthError, get_device_status
from .const import DOMAIN
from .device_profile import OvenProfile, build_profile

_LOGGER = logging.getLogger(__name__)

# What the oven supports only changes when it is physically reconfigured (e.g.
# a cavity separator is inserted or removed), so a multi-minute interval keeps
# the mode list fresh enough without hammering the SmartThings API.
UPDATE_INTERVAL = timedelta(minutes=5)


class OvenStatusCoordinator(DataUpdateCoordinator[dict]):
    """Periodically polls the oven's status and derives its current profile.

    The profile (startable modes, temperature/cook-time limits, unit, command
    style) drives the select and number entities. It is advisory for the UI
    only - the Start button re-reads the status right before sending commands.
    """

    def __init__(self, hass: HomeAssistant, device_id: str) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{device_id}_status",
            update_interval=UPDATE_INTERVAL,
        )
        self._device_id = device_id
        self.profile: OvenProfile = build_profile(None)

    async def _async_update_data(self) -> dict:
        """Fetch the latest device status and rebuild the profile."""
        try:
            status = await get_device_status(self.hass, self._device_id)
        except (SmartThingsApiError, SmartThingsAuthError) as err:
            raise UpdateFailed(str(err)) from err
        try:
            profile = build_profile(status)
        except Exception as err:  # noqa: BLE001 - never fail setup on an odd payload
            _LOGGER.exception("Could not interpret the oven status: %s", status)
            raise UpdateFailed(f"Could not interpret the oven status: {err}") from err
        if not profile.modes:
            _LOGGER.warning(
                "The oven reports no remotely startable modes (reported but "
                "unsupported: %s)", ", ".join(profile.unsupported_modes) or "none",
            )
        self.profile = profile
        return status
