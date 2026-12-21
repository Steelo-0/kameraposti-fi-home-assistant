"""Shared fixtures: a paired account with a broker that the test drives."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.kameraposti_fi.const import DOMAIN

PAIRING = {
    "account_id": 7,
    "name": "Metsätie",
    "mqtt": {
        "host": "broker.example.test",
        "port": 443,
        "path": "/mqtt",
        "username": "rk-7-abc",
        "password": "SALASANA-TESTONLY",
    },
    "token": "TOKEN-TESTONLY",
}
JSON = {"Content-Type": "application/json"}
ENTRY_DATA = {"account_id": 7, "token": PAIRING["token"], "mqtt": PAIRING["mqtt"]}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant find custom_components/kameraposti_fi."""


class FakeClient:
    """Stands in for the MQTT client: the test connects and sends messages."""

    def __init__(
        self, hass: HomeAssistant, broker: Any, topics: list[str], *, on_message, on_connection, on_auth_refused
    ) -> None:
        self.broker, self.topics = broker, topics
        self.message: Callable[[str, bytes], None] = on_message
        self.connection: Callable[[bool], None] = on_connection
        self.auth_refused: Callable[[], None] = on_auth_refused
        self.started = self.stopped = False

    async def async_start(self) -> None:
        self.started = True

    async def async_stop(self) -> None:
        self.stopped = True


@pytest.fixture
def clients():
    """Every client the integration has created, the newest last."""
    created: list[FakeClient] = []

    def _create(*args, **kwargs) -> FakeClient:
        created.append(FakeClient(*args, **kwargs))
        return created[-1]

    with patch("custom_components.kameraposti_fi.hub.KamerapostiMqttClient", _create):
        yield created


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    hass.config.language = "fi"
    entry = MockConfigEntry(domain=DOMAIN, unique_id="7", title="Kameraposti (Metsätie)", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def account(hass: HomeAssistant, entry: MockConfigEntry, clients) -> Account:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return Account(hass, entry, clients)


class Account:
    """Sends the messages Kameraposti would send."""

    def __init__(self, hass: HomeAssistant, entry: MockConfigEntry, clients: list[FakeClient]) -> None:
        self.hass, self.entry, self.clients = hass, entry, clients

    @property
    def client(self) -> FakeClient:
        return self.clients[-1]

    def device(self, camera_id: int) -> dr.DeviceEntry | None:
        devices = dr.async_entries_for_config_entry(dr.async_get(self.hass), self.entry.entry_id)
        return next((device for device in devices if (DOMAIN, str(camera_id)) in device.identifiers), None)

    async def list(self, *cameras: dict[str, Any], at: str = "2026-12-21T10:00:00+00:00") -> None:
        await self.raw("customers/7/cameras", {"schema_version": 1, "generated_at": at, "cameras": list(cameras)})

    async def detect(self, camera_id: int = 16, **changes: Any) -> None:
        payload = {
            "schema_version": 1,
            "event_id": "01J",
            "camera_id": camera_id,
            "label": "moose",
            "confidence": 0.9,
            "primary": True,
            **detection(),
            **changes,
        }
        await self.raw(f"customers/7/detections/{camera_id}", payload)

    async def raw(self, topic: str, payload: Any) -> None:
        self.client.message(topic, payload if isinstance(payload, bytes) else json.dumps(payload).encode())
        await self.hass.async_block_till_done()


def detection(**changes: Any) -> dict[str, Any]:
    return {
        "photo_id": 100,
        "timestamp": "2026-12-21T09:58:00+00:00",
        "kind": "animal",
        "species": "moose",
        "name": {"fi": "Hirvi", "en": "Moose"},
        "certain": True,
        "certainty": 0.934,
        **changes,
    }


def photo(photo_id: int = 100, at: str = "2026-12-21T09:58:00+00:00", **changes: Any) -> dict[str, Any]:
    return {"photo_id": photo_id, "captured_at": at, "is_video": False, **changes}


def camera(camera_id: int = 16, name: str | None = "Riihi", **changes: Any) -> dict[str, Any]:
    return {
        "camera_id": camera_id,
        "name": name,
        "latest_photo": photo(),
        "latest_detection": detection(),
        **changes,
    }
