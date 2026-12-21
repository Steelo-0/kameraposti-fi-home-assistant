"""Kameraposti: trail cameras, their latest photo and detections in Home Assistant."""

from __future__ import annotations

import logging

from homeassistant.const import CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant

from .api import CannotConnect, NotAuthorized, async_unpair
from .hub import KamerapostiConfigEntry, KamerapostiHub

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.IMAGE, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: KamerapostiConfigEntry) -> bool:
    """Set up one paired account."""
    entry.runtime_data = hub = KamerapostiHub(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # After the platforms: the camera list arrives right after connecting. A failed connection is retried.
    await hub.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KamerapostiConfigEntry) -> bool:
    """Disconnect and remove the entities."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: KamerapostiConfigEntry) -> None:
    """The user removed the integration: its credentials stop working in Kameraposti too."""
    try:
        await async_unpair(hass, entry.data[CONF_TOKEN])
    except NotAuthorized:
        pass  # Already removed or replaced in Kameraposti.
    except CannotConnect as err:
        _LOGGER.warning(
            "Kameraposti did not confirm that the connection was removed (%s). Remove it on the Account page", err
        )
