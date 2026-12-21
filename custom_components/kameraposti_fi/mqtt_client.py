"""The connection to Kameraposti: MQTT over WebSocket and TLS, outbound only, read only.

Separate from Home Assistant's own MQTT integration, so it works with or without one and never touches its broker.

Threads: paho-mqtt runs its network loop in its own thread and calls the ``_paho_*`` callbacks there. They only
hand the event over to Home Assistant's event loop. Blocking paho calls run on the executor.

Reconnecting is done here, not by paho, so that the waiting time grows and a wrong password is not tried in a loop.
"""

from __future__ import annotations

import logging
import random
import ssl
import threading
from asyncio import TimerHandle
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import paho.mqtt.client as mqtt
from homeassistant.core import HomeAssistant, callback

from .const import (
    AUTH_FAILURES_BEFORE_REAUTH,
    AUTH_RETRY_SECONDS,
    MQTT_KEEPALIVE_SECONDS,
    RECONNECT_MAX_SECONDS,
    RECONNECT_MIN_SECONDS,
    STABLE_CONNECTION_SECONDS,
)

_LOGGER = logging.getLogger(__name__)

# "Bad user name or password" and "not authorized", as MQTT 3.1.1 and 5 codes (paho 2 reports the latter).
_AUTH_REFUSED = frozenset({4, 5, 134, 135})


@dataclass(frozen=True, slots=True, repr=False)
class Broker:
    """Where to connect and with what. No repr: the password must not end up in a log."""

    host: str
    port: int
    path: str
    username: str
    password: str


def _code(reason_code: Any) -> int:
    # paho's ReasonCode has .value but no int().
    return int(getattr(reason_code, "value", reason_code))


class KamerapostiMqttClient:
    """One connection that stays up: connects, subscribes and reconnects until stopped."""

    def __init__(
        self,
        hass: HomeAssistant,
        broker: Broker,
        topics: list[str],
        *,
        on_message: Callable[[str, bytes], None],
        on_connection: Callable[[bool], None],
        on_auth_refused: Callable[[], None],
    ) -> None:
        self._hass = hass
        self._broker = broker
        self._topics = topics
        self._on_message = on_message
        self._on_connection = on_connection
        self._on_auth_refused = on_auth_refused
        self._client: mqtt.Client | None = None
        self._stopped = True
        self._delay = float(RECONNECT_MIN_SECONDS)
        self._auth_failures = 0
        self._reconnect_timer: TimerHandle | None = None
        self._stable_timer: TimerHandle | None = None
        # paho's loop_stop() is not safe to call from two threads at once.
        self._close_lock = threading.Lock()

    async def async_start(self) -> None:
        """Make the first attempt; later ones follow in the background."""
        self._stopped = False
        await self._hass.async_add_executor_job(self._connect)

    async def async_stop(self) -> None:
        """Disconnect and stop reconnecting."""
        self._stopped = True
        self._cancel_timers()
        client, self._client = self._client, None
        if client is not None:
            await self._hass.async_add_executor_job(self._close, client)

    # -- executor -----------------------------------------------------

    def _connect(self) -> None:
        if self._stopped:
            return
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self._broker.username,
            transport="websockets",
            reconnect_on_failure=False,
        )
        client.username_pw_set(self._broker.username, self._broker.password)
        client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
        client.ws_set_options(path=self._broker.path)
        client.on_connect = self._paho_connect
        client.on_connect_fail = self._paho_connect_fail
        client.on_disconnect = self._paho_disconnect
        client.on_subscribe = self._paho_subscribe
        client.on_message = self._paho_message
        self._client = client
        try:
            client.connect(self._broker.host, self._broker.port, keepalive=MQTT_KEEPALIVE_SECONDS)
        except (OSError, ValueError) as err:  # ssl.SSLError is an OSError
            _LOGGER.debug("Connecting to Kameraposti failed: %s", type(err).__name__)
            self._to_loop(self._lost, client, False)
            return
        client.loop_start()
        if self._stopped:
            self._close(client)

    def _close(self, client: mqtt.Client) -> None:
        with self._close_lock:
            try:
                client.disconnect()
                client.loop_stop()
            except Exception:  # noqa: BLE001 -- closing must not fail an unload
                _LOGGER.debug("Closing the connection to Kameraposti failed", exc_info=True)

    # -- paho's network thread ----------------------------------------

    def _to_loop(self, target: Callable[..., None], *args: Any) -> None:
        if not self._stopped:
            self._hass.loop.call_soon_threadsafe(target, *args)

    def _paho_connect(self, client: mqtt.Client, _data: Any, _flags: Any, reason: Any, _props: Any = None) -> None:
        code = _code(reason)
        if code == 0:
            client.subscribe([(topic, 1) for topic in self._topics])
            self._to_loop(self._connected, client)
        else:
            self._to_loop(self._lost, client, code in _AUTH_REFUSED)

    def _paho_connect_fail(self, client: mqtt.Client, _data: Any) -> None:
        self._to_loop(self._lost, client, False)

    def _paho_disconnect(self, client: mqtt.Client, _data: Any, *_args: Any) -> None:
        # Also called right after a refused connection: _lost() has then already let go of this client.
        self._to_loop(self._lost, client, False)

    def _paho_subscribe(self, _client: Any, _data: Any, _mid: int, reasons: Any, _props: Any = None) -> None:
        refused = [topic for topic, reason in zip(self._topics, reasons, strict=False) if _code(reason) >= 128]
        if refused:
            _LOGGER.warning("Kameraposti did not allow reading %s; pair Home Assistant again", ", ".join(refused))

    def _paho_message(self, _client: mqtt.Client, _data: Any, message: mqtt.MQTTMessage) -> None:
        self._to_loop(self._received, message.topic, message.payload)

    # -- event loop ---------------------------------------------------

    @callback
    def _connected(self, client: mqtt.Client) -> None:
        if self._stopped or client is not self._client:
            return
        self._auth_failures = 0
        self._stable_timer = self._hass.loop.call_later(STABLE_CONNECTION_SECONDS, self._stable)
        self._on_connection(True)

    @callback
    def _stable(self) -> None:
        self._stable_timer = None
        self._delay = float(RECONNECT_MIN_SECONDS)

    @callback
    def _received(self, topic: str, payload: bytes) -> None:
        if not self._stopped:
            self._on_message(topic, payload)

    @callback
    def _lost(self, client: mqtt.Client, auth_refused: bool) -> None:
        """The connection ended or was never made. Handled once per client."""
        if self._stopped or client is not self._client:
            return
        self._client = None
        self._cancel_timers()
        self._hass.async_add_executor_job(self._close, client)
        self._on_connection(False)

        if auth_refused:
            self._auth_failures += 1
            if self._auth_failures == AUTH_FAILURES_BEFORE_REAUTH:
                self._on_auth_refused()
            delay = RECONNECT_MIN_SECONDS if self._auth_failures == 1 else AUTH_RETRY_SECONDS
        else:
            delay = self._delay
            self._delay = min(self._delay * 2, RECONNECT_MAX_SECONDS)
        # Up to a quarter more, so that every Home Assistant does not return at the same moment.
        self._reconnect_timer = self._hass.loop.call_later(delay * random.uniform(1, 1.25), self._reconnect)

    @callback
    def _reconnect(self) -> None:
        self._reconnect_timer = None
        if not self._stopped:
            self._hass.async_add_executor_job(self._connect)

    @callback
    def _cancel_timers(self) -> None:
        for timer in (self._reconnect_timer, self._stable_timer):
            if timer is not None:
                timer.cancel()
        self._reconnect_timer = self._stable_timer = None
