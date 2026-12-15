"""Constants for the SmartThings Oven Control integration."""
from __future__ import annotations

DOMAIN = "smartthings_oven_control"

# Domain of the official SmartThings integration we borrow credentials from
SMARTTHINGS_DOMAIN = "smartthings"

# API Configuration
SMARTTHINGS_API_BASE = "https://api.smartthings.com/v1"
SMARTTHINGS_DEVICE_COMMANDS_URL = "/devices/{device_id}/commands"

# Config flow
CONF_DEVICE_ID = "device_id"
CONF_FRIENDLY_NAME = "friendly_name"
