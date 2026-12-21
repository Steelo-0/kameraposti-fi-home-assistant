"""Cameras, sensors, events and the photo, from the messages Kameraposti sends."""

from __future__ import annotations

import asyncio

import pytest
from homeassistant.components.image import async_get_image
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.kameraposti_fi.const import API_BASE, EVENT_DETECTION

from .conftest import camera, detection, photo

PHOTO_URL = f"{API_BASE}/cameras/16/latest.jpg"
JPEG = {"Content-Type": "image/jpeg"}


async def test_reads_only_its_own_account(account) -> None:
    assert account.client.started
    assert account.client.topics == ["customers/7/cameras", "customers/7/detections/+"]
    assert "SALASANA" not in repr(account.client.broker)


async def test_camera_shows_the_latest_detection_in_finnish(hass, account) -> None:
    await account.list(camera())

    state = hass.states.get("sensor.riihi_viimeisin_havainto")
    assert state.state == "Hirvi"
    assert (state.attributes["species"], state.attributes["certain"], state.attributes["certainty"]) == (
        "moose",
        True,
        93,
    )
    certainty = hass.states.get("sensor.riihi_varmuus")
    assert (certainty.state, certainty.attributes["unit_of_measurement"]) == ("93", "%")
    assert hass.states.get("sensor.riihi_viimeisin_havainto_klo").state == "2026-12-21T09:58:00+00:00"
    assert hass.states.get("image.riihi_viimeisin_kuva").state == "2026-12-21T09:58:00+00:00"


async def test_names_follow_the_language_of_home_assistant(hass, account, entry) -> None:
    hass.config.language = "en"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await account.list(
        camera(name=None, latest_detection=detection(name={"fi": "Mahdollinen hirvi", "en": "Possible moose"}))
    )
    assert hass.states.get("sensor.trail_camera_16_last_detection").state == "Possible moose"


async def test_values_are_back_after_a_restart_without_a_new_detection(hass, account, entry) -> None:
    await account.list(camera())
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "unavailable"

    await account.list(camera())
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "Hirvi"


async def test_camera_without_photos_or_detections(hass, account) -> None:
    await account.list(camera(latest_photo=None, latest_detection=None))
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "unknown"
    assert hass.states.get("sensor.riihi_varmuus").state == "unknown"
    assert hass.states.get("image.riihi_viimeisin_kuva").state == "unavailable"


async def test_list_adds_renames_and_removes_cameras(hass, account) -> None:
    await account.list(camera(), camera(17, "Suo"))
    assert hass.states.get("sensor.suo_viimeisin_havainto").state == "Hirvi"

    await account.list(camera(name="Riihitie"), at="2026-12-21T10:01:00+00:00")
    assert account.device(16).name == "Riihitie"
    assert account.device(17) is None
    assert hass.states.get("sensor.suo_viimeisin_havainto") is None

    await account.list(camera(name="Riihitie"), camera(17, "Suo"), at="2026-12-21T10:02:00+00:00")
    assert hass.states.get("sensor.suo_viimeisin_havainto").state == "Hirvi"


async def test_the_users_own_device_name_is_kept(hass, account) -> None:
    devices = dr.async_get(hass)
    await account.list(camera())
    device = account.device(16)
    devices.async_update_device(device.id, name_by_user="Oma nimi")
    events = async_capture_events(hass, EVENT_DETECTION)

    await account.list(camera(name="Uusi"), at="2026-12-21T10:01:00+00:00")
    await account.detect()
    assert devices.async_get(device.id).name_by_user == "Oma nimi"
    assert events[0].data["camera"] == "Oma nimi"


async def test_older_empty_and_broken_lists_change_nothing(hass, account) -> None:
    await account.list(camera())
    await account.list(at="2026-12-21T09:00:00+00:00")
    await account.raw("customers/7/cameras", b"")
    for broken in (
        b"{",
        b"[]",
        {"schema_version": 2},
        {"schema_version": 1, "generated_at": "x", "cameras": []},
        {"schema_version": 1, "generated_at": "2026-12-22T10:00:00+00:00", "cameras": [{"camera_id": "16"}]},
    ):
        await account.raw("customers/7/cameras", broken)
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "Hirvi"


async def test_a_broken_detection_of_one_camera_does_not_hide_the_others(hass, account) -> None:
    await account.list(camera(latest_detection={"species": 1}), camera(17, "Suo"))
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "unknown"
    assert hass.states.get("sensor.suo_viimeisin_havainto").state == "Hirvi"


async def test_list_without_the_new_fields_still_gives_the_cameras(hass, account) -> None:
    await account.list({"camera_id": 16, "name": "Riihi"})
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "unknown"


async def test_detection_fires_an_event_an_automation_can_use(hass, account) -> None:
    await account.list(camera())
    events = async_capture_events(hass, EVENT_DETECTION)
    await account.detect(photo_id=101)

    assert len(events) == 1
    device = account.device(16)
    assert events[0].data == {
        "camera_id": 16,
        "camera": "Riihi",
        "device_id": device.id,
        "image_entity": "image.riihi_viimeisin_kuva",
        "kind": "animal",
        "species": "moose",
        "name": "Hirvi",
        "certain": True,
        "certainty": 93,
        "photo_id": 101,
        "timestamp": "2026-12-21T09:58:00+00:00",
    }
    state = hass.states.get("event.riihi_havainto")
    assert (state.attributes["event_type"], state.attributes["species"], state.attributes["name"]) == (
        "animal",
        "moose",
        "Hirvi",
    )


async def test_one_event_per_photo_and_species(hass, account) -> None:
    await account.list(camera())
    events = async_capture_events(hass, EVENT_DETECTION)
    for _ in range(5):
        await account.detect()
    # "Animal" next to a species in the same photo is not news; alone it is.
    generic = {"species": "animal", "name": {"fi": "Eläin", "en": "Animal"}}
    await account.detect(primary=False, **generic)
    await account.detect(primary=False, species="person", kind="person", name={"fi": "Ihminen", "en": "Person"})
    await account.detect(photo_id=102, **generic)
    assert [(event.data["photo_id"], event.data["name"]) for event in events] == [
        (100, "Hirvi"),
        (100, "Ihminen"),
        (102, "Eläin"),
    ]


async def test_detections_that_are_not_ours_or_break_the_contract_are_ignored(hass, account) -> None:
    await account.list(camera())
    events = async_capture_events(hass, EVENT_DETECTION)
    await account.detect(camera_id=99)
    await account.raw("customers/7/detections/x", b"{}")
    await account.raw("customers/8/detections/16", b"{}")
    for change in (
        {"kind": "chair"},
        {"species": ""},
        {"name": {"fi": "Hirvi"}},
        {"certainty": 93},
        {"certainty": True},
        {"photo_id": None},
        {"timestamp": "2026-12-21T09:58:00"},
        {"schema_version": 2},
    ):
        await account.detect(**change)
    await account.raw("customers/7/detections/16", {"schema_version": 1, "camera_id": 17})
    assert events == []


async def test_photo_is_fetched_once_with_the_own_token(hass, account, aioclient_mock) -> None:
    await account.list(camera())
    assert aioclient_mock.call_count == 0
    aioclient_mock.get(PHOTO_URL, content=b"\xff\xd8eka", headers=JPEG)
    images = await asyncio.gather(*(async_get_image(hass, "image.riihi_viimeisin_kuva") for _ in range(3)))
    assert [image.content for image in images] == [b"\xff\xd8eka"] * 3
    assert aioclient_mock.call_count == 1
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == "Bearer TOKEN-TESTONLY"


async def test_a_new_photo_changes_the_link_and_is_fetched_again(hass, account, aioclient_mock) -> None:
    await account.list(camera())
    aioclient_mock.get(PHOTO_URL, content=b"\xff\xd8eka", headers=JPEG)
    await async_get_image(hass, "image.riihi_viimeisin_kuva")
    link = hass.states.get("image.riihi_viimeisin_kuva").attributes["entity_picture"]

    aioclient_mock.clear_requests()
    aioclient_mock.get(PHOTO_URL, content=b"\xff\xd8toka", headers=JPEG)
    # The same second: a burst of photos.
    await account.list(camera(latest_photo=photo(101)), at="2026-12-21T10:01:00+00:00")
    assert hass.states.get("image.riihi_viimeisin_kuva").attributes["entity_picture"] != link
    assert (await async_get_image(hass, "image.riihi_viimeisin_kuva")).content == b"\xff\xd8toka"


@pytest.mark.parametrize(
    "answer",
    [
        {"status": 500},
        {"status": 404},
        {"exc": TimeoutError()},
        {"text": "<html>", "headers": {"Content-Type": "text/html"}},
    ],
)
async def test_a_failed_photo_is_not_asked_again_at_once(hass, account, aioclient_mock, answer, freezer) -> None:
    await account.list(camera())
    aioclient_mock.get(PHOTO_URL, **answer)
    for _ in range(3):
        with pytest.raises(HomeAssistantError):
            await async_get_image(hass, "image.riihi_viimeisin_kuva")
    assert aioclient_mock.call_count == 1
    assert not hass.config_entries.flow.async_progress()


async def test_a_removed_pairing_asks_for_a_new_code(hass, account, aioclient_mock) -> None:
    await account.list(camera())
    aioclient_mock.get(PHOTO_URL, status=401)
    with pytest.raises(HomeAssistantError):
        await async_get_image(hass, "image.riihi_viimeisin_kuva")
    await hass.async_block_till_done()
    assert [flow["step_id"] for flow in hass.config_entries.flow.async_progress()] == ["reauth_confirm"]


async def test_connection_sensor_and_values_without_a_connection(hass, account) -> None:
    await account.list(camera())
    sensor = "binary_sensor.kameraposti_metsatie_yhteys"
    assert hass.states.get(sensor).state == "off"
    account.client.connection(True)
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == "on"
    account.client.connection(False)
    await hass.async_block_till_done()
    assert hass.states.get(sensor).state == "off"
    assert hass.states.get("sensor.riihi_viimeisin_havainto").state == "Hirvi"


async def test_every_entity_has_a_translated_name(hass, account, entry) -> None:
    await account.list(camera())
    for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        assert item.translation_key and item.original_name, item.entity_id


async def test_uses_nothing_home_assistant_is_about_to_remove(hass, account, caplog) -> None:
    await account.list(camera())
    await account.list(camera(name="Uusi"), at="2026-12-21T10:01:00+00:00")
    await account.detect()
    assert "Detected that custom integration" not in caplog.text
    assert "deprecated" not in caplog.text
