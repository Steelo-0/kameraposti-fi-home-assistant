"""Whether Home Assistant is connected to Kameraposti."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ACCOUNT_URL, DOMAIN, MANUFACTURER
from .hub import KamerapostiConfigEntry, KamerapostiHub


async def async_setup_entry(
    hass: HomeAssistant, entry: KamerapostiConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Set up the connection sensor of the account."""
    async_add_entities([KamerapostiConnection(entry.runtime_data)])


class KamerapostiConnection(BinarySensorEntity):
    """On while connected. The cameras keep their latest values also without a connection."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "connection"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hub: KamerapostiHub) -> None:
        self._hub = hub
        self._attr_unique_id = f"account_{hub.account_id}_connection"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"account_{hub.account_id}")},
            entry_type=DeviceEntryType.SERVICE,
            manufacturer=MANUFACTURER,
            name=hub.entry.title,
            configuration_url=ACCOUNT_URL,
        )

    @property
    def is_on(self) -> bool:
        return self._hub.connected

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, self._hub.signal_connection, self._updated))

    @callback
    def _updated(self) -> None:
        self.async_write_ha_state()
