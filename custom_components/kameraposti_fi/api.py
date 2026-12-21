"""Kameraposti's HTTPS interface: pairing, removing the pairing and the latest photo.

The integration only reads. The pairing code is the only thing it sends, besides its own token.
"""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import const


class CannotConnect(Exception):
    """Kameraposti did not answer, or answered that it cannot serve now."""


class InvalidCode(Exception):
    """The pairing code is wrong, already used or too old."""


class NotAuthorized(Exception):
    """This Home Assistant's pairing is no longer valid."""


class PhotoNotFound(Exception):
    """The camera has no photo to show."""


async def async_pair(hass: HomeAssistant, code: str) -> dict[str, Any]:
    """Exchange the code for this Home Assistant's own credentials."""
    status, data = await _request(hass, "post", "/pair", json={"code": code})
    if status == 404 and isinstance(data, dict) and data.get("error") == "invalid_code":
        raise InvalidCode
    if status != 200 or not _is_pairing(data):
        raise CannotConnect(f"pairing answered {status}")
    return data


async def async_unpair(hass: HomeAssistant, token: str) -> None:
    """Remove this Home Assistant's credentials from Kameraposti."""
    status, _ = await _request(hass, "delete", "/pair", token=token)
    if status == 401:
        raise NotAuthorized
    if status != 204:
        raise CannotConnect(f"removing the pairing answered {status}")


async def async_latest_photo(hass: HomeAssistant, token: str, camera_id: int) -> bytes:
    """The camera's latest photo as JPEG (a video's cover picture)."""
    status, data = await _request(hass, "get", f"/cameras/{camera_id}/latest.jpg", token=token)
    if status == 401:
        raise NotAuthorized
    if status == 404:
        raise PhotoNotFound
    if status != 200 or not isinstance(data, bytes):
        raise CannotConnect(f"the photo answered {status}")
    return data


async def _request(
    hass: HomeAssistant, method: str, path: str, *, json: Any = None, token: str | None = None
) -> tuple[int, Any]:
    """(status, body): bytes for a JPEG, decoded JSON for JSON, otherwise None."""
    headers = {"Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with asyncio.timeout(const.API_TIMEOUT_SECONDS):
            response = await async_get_clientsession(hass).request(
                method, f"{const.API_BASE}{path}", json=json, headers=headers, allow_redirects=False
            )
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type == "image/jpeg":
                return response.status, await response.read()
            if content_type == "application/json":
                return response.status, await response.json()
            return response.status, None
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise CannotConnect(type(err).__name__) from err


def _is_pairing(data: Any) -> bool:
    """The answer holds everything the connection needs."""
    if not isinstance(data, dict) or not isinstance(data.get("mqtt"), dict):
        return False
    mqtt = data["mqtt"]
    return (
        isinstance(data.get("account_id"), int)
        and isinstance(mqtt.get("port"), int)
        and all(isinstance(mqtt.get(key), str) and mqtt[key] for key in ("host", "path", "username", "password"))
        and isinstance(data.get("token"), str)
        and bool(data["token"])
    )
