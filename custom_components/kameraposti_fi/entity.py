"""What the camera entities have in common."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CAMERA_MODEL, DOMAIN, MANUFACTURER, PHOTOS_URL
from .hub import KamerapostiConfigEntry, KamerapostiHub
from .models import Camera


def async_add_camera_entities(
    entry: KamerapostiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[KamerapostiHub, int], Iterable[Entity]],
) -> None:
    """Create the entities of every camera, now and when a camera is added in Kameraposti."""
    hub = entry.runtime_data

    @callback
    def _add(camera_ids: Iterable[int]) -> None:
        async_add_entities([entity for camera_id in camera_ids for entity in create(hub, camera_id)])

    entry.async_on_unload(async_dispatcher_connect(hub.hass, hub.signal_new_cameras, _add))
    if hub.cameras:
        _add(list(hub.cameras))


class KamerapostiCameraEntity(Entity):
    """An entity of one camera, named after the camera."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: KamerapostiHub, camera_id: int, key: str) -> None:
        self._hub = hub
        self._camera_id = camera_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{camera_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(camera_id))},
            manufacturer=MANUFACTURER,
            model=CAMERA_MODEL,
            name=hub.camera_name(camera_id),
            via_device=(DOMAIN, f"account_{hub.account_id}"),
            configuration_url=PHOTOS_URL,
        )

    @property
    def camera(self) -> Camera | None:
        """The camera's latest state; None when it was just removed from the list."""
        return self._hub.cameras.get(self._camera_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, self._hub.signal_camera(self._camera_id), self._updated)
        )

    @callback
    def _updated(self) -> None:
        self.async_write_ha_state()
