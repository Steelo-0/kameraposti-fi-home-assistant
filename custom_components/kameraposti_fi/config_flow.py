"""Setup: the pairing code from Kameraposti's Account page. Nothing else is asked."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_TOKEN

from .api import CannotConnect, InvalidCode, async_pair
from .const import ACCOUNT_URL, CONF_ACCOUNT_ID, CONF_CODE, CONF_MQTT, DOMAIN

_LOGGER = logging.getLogger(__name__)

CODE_SCHEMA = vol.Schema({vol.Required(CONF_CODE): str})


class KamerapostiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pair Home Assistant with a Kameraposti account."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add an account. A code of an account that is already here renews its credentials."""
        errors, paired = await self._async_pair(user_input)
        if paired is None:
            return self._form("user", errors)
        await self.async_set_unique_id(str(paired["account_id"]))
        self._abort_if_unique_id_configured(updates=_entry_data(paired), error="credentials_renewed")
        return self.async_create_entry(title=_title(paired), data=_entry_data(paired))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The pairing was removed or replaced in Kameraposti."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a new code for the same account."""
        errors, paired = await self._async_pair(user_input)
        if paired is None:
            return self._form("reauth_confirm", errors)
        await self.async_set_unique_id(str(paired["account_id"]))
        self._abort_if_unique_id_mismatch(reason="wrong_account")
        return self.async_update_reload_and_abort(self._get_reauth_entry(), data=_entry_data(paired))

    async def _async_pair(self, user_input: dict[str, Any] | None) -> tuple[dict[str, str], dict[str, Any] | None]:
        if user_input is None:
            return {}, None
        try:
            return {}, await async_pair(self.hass, user_input[CONF_CODE].strip())
        except InvalidCode:
            return {CONF_CODE: "invalid_code"}, None
        except CannotConnect as err:
            _LOGGER.debug("Pairing with Kameraposti failed: %s", err)
            return {"base": "cannot_connect"}, None

    def _form(self, step_id: str, errors: dict[str, str]) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step_id,
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={"account_url": ACCOUNT_URL},
        )


def _title(paired: dict[str, Any]) -> str:
    name = paired.get("name")
    return f"Kameraposti ({name})" if isinstance(name, str) and name.strip() else "Kameraposti"


def _entry_data(paired: dict[str, Any]) -> dict[str, Any]:
    """Only what the connection needs, not everything the service happened to answer."""
    return {
        CONF_ACCOUNT_ID: paired["account_id"],
        CONF_TOKEN: paired["token"],
        CONF_MQTT: {key: paired["mqtt"][key] for key in ("host", "port", "path", "username", "password")},
    }
