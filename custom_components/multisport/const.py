"""Constants for the MultiSport integration."""

from homeassistant.const import Platform

DOMAIN = "multisport"
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

# Configuration constants
CONF_UPDATE_INTERVAL = "update_interval"
DEFAULT_UPDATE_INTERVAL = 60  # Minutes

# Services
SERVICE_FORCE_UPDATE = "force_update"
