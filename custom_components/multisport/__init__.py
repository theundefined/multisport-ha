"""The MultiSport integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import cast

import homeassistant.helpers.config_validation as cv
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    ServiceValidationError,
)
from homeassistant.helpers.typing import ConfigType

from .api import CannotConnect, InvalidAuth, MultisportApi
from .const import (
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    PLATFORMS,
    SERVICE_FORCE_UPDATE,
)
from .coordinator import MultisportDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _update_interval(entry: ConfigEntry) -> timedelta:
    """Return the configured update interval."""
    minutes = entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
    # The options form used to accept 0, which means polling without a break
    return timedelta(minutes=max(1, minutes))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the service, common to all accounts."""

    async def async_force_update(call: ServiceCall) -> None:
        """Handle the service call to force an update."""
        coordinators = list(hass.data.get(DOMAIN, {}).values())
        if not coordinators:
            raise ServiceValidationError("No MultiSport account is loaded")
        for coordinator in coordinators:
            await coordinator.async_request_refresh()

    hass.services.async_register(DOMAIN, SERVICE_FORCE_UPDATE, async_force_update)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MultiSport from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    # --- API and Coordinator Setup ---
    api = MultisportApi(
        hass,
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
    )

    try:
        client = await api.async_authenticate()
    except InvalidAuth as err:
        # Asks for a new password. ConfigEntryNotReady would keep retrying the rejected one.
        raise ConfigEntryAuthFailed(str(err)) from err
    except CannotConnect as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = MultisportDataUpdateCoordinator(
        hass,
        client=client,
        entry=entry,
        update_interval=_update_interval(entry),
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.close()
        raise
    hass.data[DOMAIN][entry.entry_id] = coordinator

    # --- Options Listener ---
    entry.async_on_unload(entry.add_update_listener(async_update_options))

    # --- Platform Setup ---
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    # Unload platforms
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if unload_ok:
        # Get the coordinator from hass.data and close the client session
        coordinator: MultisportDataUpdateCoordinator = hass.data[DOMAIN].pop(
            entry.entry_id
        )
        await coordinator.client.close()

    return cast(bool, unload_ok)  # Cast to bool to satisfy mypy


async def async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update."""
    _LOGGER.debug("Handling MultiSport options update")
    coordinator: MultisportDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    update_interval = _update_interval(entry)
    if update_interval != coordinator.update_interval:
        coordinator.update_interval = update_interval
        # The next update is already scheduled at the old interval
        await coordinator.async_request_refresh()
