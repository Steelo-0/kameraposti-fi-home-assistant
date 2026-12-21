"""Diagnostics for a support request: no credentials, camera names or photos."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_MQTT
from .hub import KamerapostiConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: KamerapostiConfigEntry) -> dict[str, Any]:
    """The state of the connection and what each camera has. An allow-list, so a new secret cannot slip in."""
    hub = entry.runtime_data
    return {
        "account_id": hub.account_id,
        "broker": entry.data[CONF_MQTT]["host"],
        "connected": hub.connected,
        "cameras": [
            {
                "camera_id": camera.camera_id,
                "photo_id": camera.photo.photo_id if camera.photo else None,
                "photo_time": camera.photo.captured_at.isoformat() if camera.photo else None,
                "detection": camera.detection.species if camera.detection else None,
                "detection_time": camera.detection.timestamp.isoformat() if camera.detection else None,
            }
            for camera in hub.cameras.values()
        ],
    }
