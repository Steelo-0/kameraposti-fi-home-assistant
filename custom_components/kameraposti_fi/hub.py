"""One paired Kameraposti account: its cameras, their latest state and the detections."""

from __future__ import annotations

import logging
from collections import OrderedDict

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    CONF_ACCOUNT_ID,
    CONF_MQTT,
    DEDUP_SIZE,
    DOMAIN,
    EVENT_DETECTION,
    GENERIC_SPECIES,
)
from .models import Camera, CameraList, Detection, InvalidMessage, parse_camera_list, parse_detection
from .mqtt_client import Broker, KamerapostiMqttClient

_LOGGER = logging.getLogger(__name__)

type KamerapostiConfigEntry = ConfigEntry[KamerapostiHub]


class KamerapostiHub:
    """Receives the account's camera list and detections and tells the entities."""

    def __init__(self, hass: HomeAssistant, entry: KamerapostiConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.account_id: int = entry.data[CONF_ACCOUNT_ID]
        self.token: str = entry.data[CONF_TOKEN]
        self.connected = False
        self.cameras: dict[int, Camera] = {}
        self._list: CameraList | None = None
        self._fired: OrderedDict[tuple[int, str], None] = OrderedDict()
        self._list_topic = f"customers/{self.account_id}/cameras"
        self._detection_prefix = f"customers/{self.account_id}/detections/"
        self._client = KamerapostiMqttClient(
            hass,
            Broker(**entry.data[CONF_MQTT]),
            [self._list_topic, f"{self._detection_prefix}+"],
            on_message=self._message,
            on_connection=self._connection,
            on_auth_refused=self.async_request_new_code,
        )

    # -- signals the entities listen to --------------------------------

    @property
    def signal_connection(self) -> str:
        return f"{DOMAIN}_{self.entry.entry_id}_connection"

    @property
    def signal_new_cameras(self) -> str:
        return f"{DOMAIN}_{self.entry.entry_id}_new_cameras"

    def signal_camera(self, camera_id: int) -> str:
        return f"{DOMAIN}_{self.entry.entry_id}_camera_{camera_id}"

    def signal_detection(self, camera_id: int) -> str:
        return f"{DOMAIN}_{self.entry.entry_id}_detection_{camera_id}"

    # -- life cycle ----------------------------------------------------

    async def async_start(self) -> None:
        await self._client.async_start()

    async def async_stop(self) -> None:
        await self._client.async_stop()

    @callback
    def async_request_new_code(self) -> None:
        """The pairing was removed or replaced: Home Assistant asks the user for a new code."""
        self.entry.async_start_reauth(self.hass)

    def camera_name(self, camera_id: int) -> str:
        camera = self.cameras.get(camera_id)
        if camera is not None and camera.name:
            return camera.name
        return f"{'Riistakamera' if self.hass.config.language.startswith('fi') else 'Trail camera'} {camera_id}"

    # -- messages ------------------------------------------------------

    @callback
    def _connection(self, connected: bool) -> None:
        if connected != self.connected:
            self.connected = connected
            _LOGGER.debug("Kameraposti %s", "connected" if connected else "disconnected")
            async_dispatcher_send(self.hass, self.signal_connection)

    @callback
    def _message(self, topic: str, payload: bytes) -> None:
        try:
            if topic == self._list_topic:
                if payload:  # An empty retained message is "no list", not "no cameras".
                    self._apply_list(parse_camera_list(payload))
            elif topic.startswith(self._detection_prefix):
                self._apply_detection(topic.removeprefix(self._detection_prefix), payload)
        except InvalidMessage as err:
            _LOGGER.debug("Ignored a message on %s: %s", topic, err)

    @callback
    def _apply_list(self, new: CameraList) -> None:
        if self._list is not None and new.generated_at < self._list.generated_at:
            return
        old, self.cameras, self._list = self.cameras, new.cameras, new
        self._sync_devices()
        added = [camera_id for camera_id in new.cameras if camera_id not in old]
        if added:
            async_dispatcher_send(self.hass, self.signal_new_cameras, added)
        for camera_id, camera in new.cameras.items():
            if camera_id in old and old[camera_id] != camera:
                async_dispatcher_send(self.hass, self.signal_camera(camera_id))

    def _devices(self) -> dict[int, dr.DeviceEntry]:
        """The camera devices of this account by camera number; the account's own device is not a camera."""
        return {
            int(value): device
            for device in dr.async_entries_for_config_entry(dr.async_get(self.hass), self.entry.entry_id)
            for domain, value in device.identifiers
            if domain == DOMAIN and value.isdecimal()
        }

    @callback
    def _sync_devices(self) -> None:
        """Remove cameras that are no longer on the list and follow name changes.

        A name the user gave the device in Home Assistant is kept: only Kameraposti's own name changes.
        """
        registry = dr.async_get(self.hass)
        for camera_id, device in self._devices().items():
            if camera_id not in self.cameras:
                registry.async_update_device(device.id, remove_config_entry_id=self.entry.entry_id)
            elif device.name != (name := self.camera_name(camera_id)):
                registry.async_update_device(device.id, name=name)

    @callback
    def _apply_detection(self, camera: str, payload: bytes) -> None:
        if not camera.isdecimal():
            raise InvalidMessage("the topic has no camera number")
        message = parse_detection(int(camera), payload)
        detection = message.detection
        if message.camera_id not in self.cameras:
            return
        if detection.species == GENERIC_SPECIES and not message.primary:
            return
        # One event per photo and species: five moose in a photo, or a message sent twice, is one event.
        key = (detection.photo_id, detection.species)
        if key in self._fired:
            return
        self._fired[key] = None
        if len(self._fired) > DEDUP_SIZE:
            self._fired.popitem(last=False)

        async_dispatcher_send(self.hass, self.signal_detection(message.camera_id), detection)
        self.hass.bus.async_fire(EVENT_DETECTION, self._event_data(message.camera_id, detection))

    def _event_data(self, camera_id: int, detection: Detection) -> dict[str, object]:
        """What an automation gets. The device and the photo entity are there so it need not look them up."""
        device = self._devices().get(camera_id)
        return {
            "camera_id": camera_id,
            "camera": (device.name_by_user if device else None) or self.camera_name(camera_id),
            "device_id": device.id if device else None,
            "image_entity": er.async_get(self.hass).async_get_entity_id(
                Platform.IMAGE, DOMAIN, f"{camera_id}_latest_photo"
            ),
            **detection_attributes(detection),
            "name": detection.name(self.hass.config.language),
            "timestamp": detection.timestamp.isoformat(),
        }


def detection_attributes(detection: Detection) -> dict[str, object]:
    """The same values in the event, the event entity and the sensor's attributes; certainty in per cent."""
    return {
        "kind": detection.kind,
        "species": detection.species,
        "certain": detection.certain,
        "certainty": None if detection.certainty is None else round(detection.certainty * 100),
        "photo_id": detection.photo_id,
    }
