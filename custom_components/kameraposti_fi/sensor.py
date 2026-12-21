"""The camera's latest detection: what, how certain and when.

The values come with the camera list, which Kameraposti's broker keeps: they are back right after a restart.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import KamerapostiCameraEntity, async_add_camera_entities
from .hub import KamerapostiConfigEntry, KamerapostiHub, detection_attributes
from .models import Detection


@dataclass(frozen=True, kw_only=True)
class KamerapostiSensorDescription(SensorEntityDescription):
    """A value of the latest detection."""

    value: Callable[[Detection, str], str | float | datetime | None]
    details: bool = False


SENSORS = (
    KamerapostiSensorDescription(
        key="last_detection", value=lambda detection, language: detection.name(language), details=True
    ),
    KamerapostiSensorDescription(
        key="certainty",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda detection, _: None if detection.certainty is None else round(detection.certainty * 100),
    ),
    KamerapostiSensorDescription(
        key="last_detection_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda detection, _: detection.timestamp,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: KamerapostiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the sensors of every camera."""
    async_add_camera_entities(
        entry,
        async_add_entities,
        lambda hub, camera_id: [KamerapostiSensor(hub, camera_id, description) for description in SENSORS],
    )


class KamerapostiSensor(KamerapostiCameraEntity, SensorEntity):
    """One value of the camera's latest detection; unknown until the camera has detected something."""

    entity_description: KamerapostiSensorDescription

    def __init__(self, hub: KamerapostiHub, camera_id: int, description: KamerapostiSensorDescription) -> None:
        super().__init__(hub, camera_id, description.key)
        self.entity_description = description

    @property
    def _detection(self) -> Detection | None:
        return self.camera.detection if self.camera is not None else None

    @property
    def native_value(self) -> str | float | datetime | None:
        if self._detection is None:
            return None
        return self.entity_description.value(self._detection, self.hass.config.language)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._detection is None or not self.entity_description.details:
            return None
        return detection_attributes(self._detection)
