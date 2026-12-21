"""The camera's latest photo, fetched from Kameraposti once per photo and only when it is looked at."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import CannotConnect, NotAuthorized, PhotoNotFound, async_latest_photo
from .const import PHOTO_RETRY_SECONDS
from .entity import KamerapostiCameraEntity, async_add_camera_entities
from .hub import KamerapostiConfigEntry, KamerapostiHub
from .models import Photo

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: KamerapostiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the latest photo of every camera."""
    async_add_camera_entities(
        entry, async_add_entities, lambda hub, camera_id: [KamerapostiLatestPhoto(hub, camera_id)]
    )


class KamerapostiLatestPhoto(KamerapostiCameraEntity, ImageEntity):
    """The latest photo; its state is the time the photo was taken."""

    _attr_content_type = "image/jpeg"

    def __init__(self, hub: KamerapostiHub, camera_id: int) -> None:
        KamerapostiCameraEntity.__init__(self, hub, camera_id, "latest_photo")
        ImageEntity.__init__(self, hub.hass)
        self._content: bytes | None = None
        self._content_photo_id: int | None = None
        self._retry_at = 0.0
        self._lock = asyncio.Lock()
        self._photo_id = self._photo.photo_id if self._photo is not None else None

    @property
    def _photo(self) -> Photo | None:
        return self.camera.photo if self.camera is not None else None

    @property
    def available(self) -> bool:
        return self._photo is not None

    @property
    def image_last_updated(self) -> datetime | None:
        return self._photo.captured_at if self._photo is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return (
            None if self._photo is None else {"photo_id": self._photo.photo_id, "is_video": self._photo.is_video}
        )

    @callback
    def _updated(self) -> None:
        photo_id = self._photo.photo_id if self._photo is not None else None
        if photo_id != self._photo_id:
            self._photo_id = photo_id
            self._retry_at = 0.0
            # A new link makes the browser load the new photo also when two photos share the same second.
            self.async_update_token()
        super()._updated()

    async def async_image(self) -> bytes | None:
        """The photo's bytes. One fetch at a time; the others wait for it and use its result."""
        async with self._lock:
            photo = self._photo
            if photo is None:
                return None
            if self._content_photo_id == photo.photo_id:
                return self._content
            if self.hass.loop.time() < self._retry_at:
                return None
            try:
                content = await async_latest_photo(self.hass, self._hub.token, self._camera_id)
            except NotAuthorized:
                self._hub.async_request_new_code()
            except PhotoNotFound:
                _LOGGER.debug("%s: Kameraposti has no photo to show", self.entity_id)
            except CannotConnect as err:
                _LOGGER.warning("%s: could not load the latest photo: %s", self.entity_id, err)
            else:
                self._content, self._content_photo_id = content, photo.photo_id
                return content
            self._retry_at = self.hass.loop.time() + PHOTO_RETRY_SECONDS
            return None
