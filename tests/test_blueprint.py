"""The ready-made automation: loads, and notifies only about what was chosen."""

from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import Mock

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.template import render_complex
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    mock_integration,
    mock_platform,
)

from custom_components.kameraposti_fi.const import DOMAIN

from .conftest import camera

BLUEPRINT = Path(__file__).parent.parent / "blueprints" / "automation" / DOMAIN / "ilmoita_havainnosta.yaml"
PERSON = {"species": "person", "kind": "person", "name": {"fi": "Ihminen", "en": "Person"}}
MAYBE = {"certain": False, "certainty": None, "name": {"fi": "Mahdollinen hirvi", "en": "Possible moose"}}


@pytest.fixture
async def notify(hass, account, tmp_path):
    """Set up the automation with the given inputs; returns the notifications the phone would get."""
    hass.config.config_dir = str(tmp_path)
    target = tmp_path / "blueprints" / "automation" / DOMAIN
    target.mkdir(parents=True)
    shutil.copy(BLUEPRINT, target)

    # The phone. The fields are those of the mobile_app integration's own notify action.
    sent: list[dict] = []
    schema = cv.DEVICE_ACTION_BASE_SCHEMA.extend(
        {
            vol.Required("type"): "notify",
            vol.Required("message"): cv.template,
            vol.Optional("title"): cv.template,
            vol.Optional("data"): cv.template_complex,
        }
    )

    async def _send(hass, config, variables, _context):
        data = render_complex(config["data"], variables)
        title, message = (config[key].async_render(variables, parse_result=False) for key in ("title", "message"))
        sent.append({"title": title, "message": message, **data})

    mock_integration(hass, MockModule("mobile_app"))
    mock_platform(
        hass,
        "mobile_app.device_action",
        Mock(
            ACTION_SCHEMA=schema,
            async_call_action_from_config=_send,
            spec=["ACTION_SCHEMA", "async_call_action_from_config"],
        ),
    )
    phone_entry = MockConfigEntry(domain="mobile_app")
    phone_entry.add_to_hass(hass)
    phone_entry.mock_state(hass, ConfigEntryState.LOADED)
    phone = dr.async_get(hass).async_get_or_create(
        config_entry_id=phone_entry.entry_id, identifiers={("mobile_app", "x")}
    )
    await account.list(camera(), camera(17, "Suo"))

    async def _setup(**inputs) -> list[dict]:
        blueprint = {"path": f"{DOMAIN}/{BLUEPRINT.name}", "input": {"puhelin": phone.id, **inputs}}
        assert await async_setup_component(hass, "automation", {"automation": {"use_blueprint": blueprint}})
        await hass.async_block_till_done()
        assert [state.state for state in hass.states.async_all("automation")] == ["on"]
        return sent

    return _setup


async def test_notifies_about_everything_by_default(hass, account, notify) -> None:
    sent = await notify()
    await account.detect()
    await account.detect(**PERSON)
    await account.detect(photo_id=101, **MAYBE)
    assert sent[0] == {
        "title": "Riihi",
        "message": "Hirvi (93 %)",
        "image": "/api/image_proxy/image.riihi_viimeisin_kuva",
        "tag": "kameraposti-100-moose",
        "group": "kameraposti",
    }
    assert [item["message"] for item in sent] == ["Hirvi (93 %)", "Ihminen (93 %)", "Mahdollinen hirvi"]


async def test_notifies_only_about_the_chosen_species_and_cameras(hass, account, notify) -> None:
    device = dr.async_get(hass).async_get_device({(DOMAIN, "16")})
    sent = await notify(kamerat=[device.id], lajit=["moose"], vain_varmat=True)
    await account.detect(17)
    await account.detect(photo_id=101, **PERSON)
    await account.detect(photo_id=102, **MAYBE)
    await account.detect(photo_id=103)
    assert [item["tag"] for item in sent] == ["kameraposti-103-moose"]


async def test_all_animals_covers_species_that_are_not_on_the_list(hass, account, notify) -> None:
    sent = await notify(lajit=["kind:animal"])
    await account.detect(species="squirrel", name={"fi": "Orava", "en": "Squirrel"})
    await account.detect(photo_id=101, **PERSON)
    assert [item["message"] for item in sent] == ["Orava (93 %)"]
