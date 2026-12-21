"""An event for automations: an animal, a person or a vehicle was detected."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import KINDS
from .entity import KamerapostiCameraEntity, async_add_camera_entities
from .hub import KamerapostiConfigEntry, KamerapostiHub, detection_attributes
from .models import Detection


async def async_setup_entry(
    hass: HomeAssistant, entry: KamerapostiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the detection event of every camera."""
    async_add_camera_entities(
        entry, async_add_entities, lambda hub, camera_id: [KamerapostiDetectionEvent(hub, camera_id)]
    )


class KamerapostiDetectionEvent(KamerapostiCameraEntity, EventEntity):
    """Fires once per photo and species."""

    _attr_event_types = list(KINDS)

    def __init__(self, hub: KamerapostiHub, camera_id: int) -> None:
        super().__init__(hub, camera_id, "detection")

    async def async_added_to_hass(self) -> None:
        # Not the camera's own updates: a new photo without a detection is no event.
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self._hub.signal_detection(self._camera_id), self._detected)
        )

    @callback
    def _detected(self, detection: Detection) -> None:
        attributes = detection_attributes(detection)
        del attributes["kind"]  # the event type
        self._trigger_event(detection.kind, {**attributes, "name": detection.name(self.hass.config.language)})
        self.async_write_ha_state()
