"""The connection: retries, a refused password and stopping, with paho replaced."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from custom_components.kameraposti_fi import mqtt_client
from custom_components.kameraposti_fi.const import AUTH_RETRY_SECONDS, RECONNECT_MAX_SECONDS
from custom_components.kameraposti_fi.mqtt_client import Broker, KamerapostiMqttClient


class Harness:
    def __init__(self, hass) -> None:
        self.hass = hass
        self.pahos: list[MagicMock] = []
        self.connections: list[bool] = []
        self.messages: list[tuple[str, bytes]] = []
        self.refusals = 0
        self.delays: list[float] = []
        self.connect_error: Exception | None = None
        self.client = KamerapostiMqttClient(
            hass,
            Broker("broker.example.test", 443, "/mqtt", "rk-7-abc", "x"),
            ["a", "b/+"],
            on_message=lambda topic, payload: self.messages.append((topic, payload)),
            on_connection=self.connections.append,
            on_auth_refused=self._refused,
        )

    def _refused(self) -> None:
        self.refusals += 1

    def paho(self, **_kwargs) -> MagicMock:
        self.pahos.append(MagicMock())
        self.pahos[-1].connect.side_effect = self.connect_error
        return self.pahos[-1]

    async def answer(self, code: int) -> None:
        paho = self.pahos[-1]
        paho.on_connect(paho, None, None, code)
        if code:
            paho.on_disconnect(paho, None, None, code)  # paho calls it right after a refusal
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def retry(self) -> None:
        """Do now what the timer would do later."""
        self.client._cancel_timers()
        self.client._reconnect()
        await self.hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
async def harness(hass):
    h = Harness(hass)
    real = hass.loop.call_later

    def _call_later(delay, target, *args):
        if getattr(target, "__name__", "") == "_reconnect":
            h.delays.append(delay)
        return real(delay, target, *args)

    with (
        patch.object(mqtt_client.mqtt, "Client", h.paho),
        patch.object(hass.loop, "call_later", _call_later),
        patch.object(mqtt_client.random, "uniform", return_value=1),
    ):
        await h.client.async_start()
        yield h
        await h.client.async_stop()


async def test_connects_encrypted_and_subscribes(harness) -> None:
    paho = harness.pahos[0]
    paho.tls_set.assert_called_once()
    paho.tls_insecure_set.assert_not_called()
    paho.connect.assert_called_once_with("broker.example.test", 443, keepalive=60)
    await harness.answer(0)
    paho.subscribe.assert_called_once_with([("a", 1), ("b/+", 1)])
    assert harness.connections == [True]
    paho.on_message(paho, None, MagicMock(topic="a", payload=b"1"))
    await harness.hass.async_block_till_done(wait_background_tasks=True)
    assert harness.messages == [("a", b"1")]


async def test_waits_longer_after_each_failure(harness) -> None:
    for _ in range(9):
        paho = harness.pahos[-1]
        paho.on_disconnect(paho, None)
        await harness.hass.async_block_till_done(wait_background_tasks=True)
        await harness.retry()
    assert harness.delays == [2, 4, 8, 16, 32, 64, 128, 256, RECONNECT_MAX_SECONDS]
    # A connection that stays up starts from the beginning again.
    await harness.answer(0)
    harness.client._stable_timer.cancel()  # the timer that would call this later
    harness.client._stable()
    harness.pahos[-1].on_disconnect(harness.pahos[-1], None)
    await harness.hass.async_block_till_done(wait_background_tasks=True)
    assert harness.delays[-1] == 2


async def test_no_network_at_start_is_retried(hass) -> None:
    h = Harness(hass)
    h.connect_error = OSError("no route")
    with patch.object(mqtt_client.mqtt, "Client", h.paho):
        await h.client.async_start()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert h.connections == [False]
        h.connect_error = None
        await h.retry()
        await h.answer(0)
        assert h.connections == [False, True]
        await h.client.async_stop()


async def test_a_refused_password_asks_for_a_code_once_and_is_not_hammered(harness) -> None:
    await harness.answer(135)
    assert (harness.refusals, harness.delays) == (0, [2])
    for _ in range(3):
        await harness.retry()
        await harness.answer(135)
    assert harness.refusals == 1
    assert harness.delays == [2, AUTH_RETRY_SECONDS, AUTH_RETRY_SECONDS, AUTH_RETRY_SECONDS]


async def test_stopping_ends_everything(harness) -> None:
    await harness.answer(0)
    paho = harness.pahos[-1]
    await harness.client.async_stop()
    paho.disconnect.assert_called_once()
    paho.loop_stop.assert_called_once()
    paho.on_disconnect(paho, None)
    paho.on_message(paho, None, MagicMock(topic="a", payload=b"1"))
    await harness.hass.async_block_till_done(wait_background_tasks=True)
    assert (harness.connections, harness.messages, harness.delays) == ([True], [], [])


async def test_a_late_event_of_an_old_connection_is_ignored(harness) -> None:
    old = harness.pahos[-1]
    old.on_disconnect(old, None)
    await harness.hass.async_block_till_done(wait_background_tasks=True)
    await harness.retry()
    await harness.answer(0)
    old.on_disconnect(old, None)
    await harness.hass.async_block_till_done(wait_background_tasks=True)
    assert harness.connections == [False, True]


async def test_a_topic_that_is_not_allowed_is_logged(harness, caplog) -> None:
    paho = harness.pahos[-1]
    paho.on_subscribe(paho, None, 1, [1, 128])
    assert "did not allow reading b/+" in caplog.text
