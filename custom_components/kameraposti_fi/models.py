"""Messages from Kameraposti: parsed and validated, nothing else is let through.

docs/kameraposti-ha-mqtt-contract-v1.md (v1.2) in Kameraposti's repository is the contract. Unknown fields are
ignored. A message that breaks the contract raises InvalidMessage and changes nothing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .const import KINDS, SCHEMA_VERSION


class InvalidMessage(ValueError):
    """The message does not follow the contract."""


@dataclass(frozen=True, slots=True)
class Detection:
    """What was seen in one photo. ``certainty`` is 0-1, None when Kameraposti does not know it."""

    photo_id: int
    timestamp: datetime
    kind: str
    species: str
    names: dict[str, str]
    certain: bool
    certainty: float | None

    def name(self, language: str) -> str:
        """The name in Finnish or English, "Mahdollinen hirvi" when the species is not certain."""
        return self.names["fi" if language.startswith("fi") else "en"]


@dataclass(frozen=True, slots=True)
class Photo:
    """The camera's latest photo; the picture itself is fetched separately."""

    photo_id: int
    captured_at: datetime
    is_video: bool


@dataclass(frozen=True, slots=True)
class Camera:
    """One camera on the account's list."""

    camera_id: int
    name: str | None
    photo: Photo | None = None
    detection: Detection | None = None


@dataclass(frozen=True, slots=True)
class CameraList:
    """The account's cameras. The list decides which cameras exist."""

    generated_at: datetime
    cameras: dict[int, Camera] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DetectionMessage:
    """One detection as it happens. ``primary``: the main detection of the photo."""

    camera_id: int
    primary: bool
    detection: Detection


def parse_camera_list(payload: bytes) -> CameraList:
    """The retained camera list."""
    data = _object(payload)
    cameras = data.get("cameras")
    if not isinstance(cameras, list):
        raise InvalidMessage("cameras is not a list")
    parsed: dict[int, Camera] = {}
    for item in cameras:
        if not isinstance(item, dict):
            raise InvalidMessage("a camera is not an object")
        camera_id = _positive_int(item.get("camera_id"), "camera_id")
        name = item.get("name")
        parsed[camera_id] = Camera(
            camera_id=camera_id,
            name=name.strip() or None if isinstance(name, str) else None,
            photo=_optional(_photo, item.get("latest_photo")),
            detection=_optional(_detection, item.get("latest_detection")),
        )
    return CameraList(generated_at=_time(data.get("generated_at"), "generated_at"), cameras=parsed)


def parse_detection(camera_id: int, payload: bytes) -> DetectionMessage:
    """One detection message of the camera in the topic."""
    data = _object(payload)
    if data.get("camera_id") != camera_id:
        raise InvalidMessage("camera_id does not match the topic")
    return DetectionMessage(camera_id=camera_id, primary=data.get("primary") is True, detection=_detection(data))


def _optional[T](parse: Any, value: Any) -> T | None:
    """A broken photo or detection of one camera must not hide the camera list."""
    if not isinstance(value, dict):
        return None
    try:
        return parse(value)
    except InvalidMessage:
        return None


def _photo(data: dict[str, Any]) -> Photo:
    return Photo(
        photo_id=_positive_int(data.get("photo_id"), "photo_id"),
        captured_at=_time(data.get("captured_at"), "captured_at"),
        is_video=data.get("is_video") is True,
    )


def _detection(data: dict[str, Any]) -> Detection:
    kind, species, names, certainty = (data.get(key) for key in ("kind", "species", "name", "certainty"))
    if kind not in KINDS:
        raise InvalidMessage("unknown kind")
    if not isinstance(species, str) or not species:
        raise InvalidMessage("species is missing")
    if not isinstance(names, dict) or not all(
        isinstance(names.get(lang), str) and names[lang] for lang in ("fi", "en")
    ):
        raise InvalidMessage("name is missing")
    if certainty is not None and (
        isinstance(certainty, bool) or not isinstance(certainty, int | float) or not 0 <= certainty <= 1
    ):
        raise InvalidMessage("certainty is not between 0 and 1")
    return Detection(
        photo_id=_positive_int(data.get("photo_id"), "photo_id"),
        timestamp=_time(data.get("timestamp"), "timestamp"),
        kind=kind,
        species=species,
        names={"fi": names["fi"], "en": names["en"]},
        certain=data.get("certain") is True,
        certainty=certainty,
    )


def _object(payload: bytes) -> dict[str, Any]:
    try:
        data = json.loads(payload)
    except ValueError as err:
        raise InvalidMessage("not JSON") from err
    if not isinstance(data, dict):
        raise InvalidMessage("not an object")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise InvalidMessage("unsupported schema_version")
    return data


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidMessage(f"{name} is not a positive integer")
    return value


def _time(value: Any, name: str) -> datetime:
    parsed = dt_util.parse_datetime(value) if isinstance(value, str) else None
    if parsed is None or parsed.tzinfo is None:
        raise InvalidMessage(f"{name} is not a time with an offset")
    return dt_util.as_utc(parsed)
