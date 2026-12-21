"""Pairing, renewing and removing the connection, and what diagnostics reveal."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType

from custom_components.kameraposti_fi.const import API_BASE, DOMAIN
from custom_components.kameraposti_fi.diagnostics import async_get_config_entry_diagnostics

from .conftest import ENTRY_DATA, JSON, PAIRING, camera

PAIR_URL = f"{API_BASE}/pair"
ROOT = Path(__file__).parent.parent / "custom_components" / DOMAIN


async def _start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


async def test_pairing_needs_only_the_code(hass, clients, aioclient_mock) -> None:
    aioclient_mock.post(PAIR_URL, json={**PAIRING, "extra": 1}, headers=JSON)
    form = await _start(hass)
    assert (form["type"], list(form["data_schema"].schema)) == (FlowResultType.FORM, ["code"])
    done = await hass.config_entries.flow.async_configure(form["flow_id"], {"code": " abcd-efgh "})
    await hass.async_block_till_done()

    assert (done["type"], done["title"], done["data"]) == (
        FlowResultType.CREATE_ENTRY,
        "Kameraposti (Metsätie)",
        ENTRY_DATA,
    )
    # The code is all that is sent: nothing about this home.
    assert aioclient_mock.mock_calls[0][2] == {"code": "abcd-efgh"}
    assert clients[-1].started


@pytest.mark.parametrize(
    ("answer", "errors"),
    [
        ({"status": 404, "json": {"error": "invalid_code"}, "headers": JSON}, {"code": "invalid_code"}),
        ({"status": 404, "text": "not found"}, {"base": "cannot_connect"}),
        ({"status": 503, "json": {"error": "unavailable"}, "headers": JSON}, {"base": "cannot_connect"}),
        ({"status": 429, "text": ""}, {"base": "cannot_connect"}),
        ({"status": 200, "json": {"account_id": 7}, "headers": JSON}, {"base": "cannot_connect"}),
        ({"exc": TimeoutError()}, {"base": "cannot_connect"}),
    ],
)
async def test_a_failed_pairing_can_be_tried_again(hass, clients, aioclient_mock, answer, errors) -> None:
    aioclient_mock.post(PAIR_URL, **answer)
    form = await _start(hass)
    failed = await hass.config_entries.flow.async_configure(form["flow_id"], {"code": "ABCD-EFGH"})
    assert (failed["type"], failed["errors"]) == (FlowResultType.FORM, errors)

    aioclient_mock.clear_requests()
    aioclient_mock.post(PAIR_URL, json=PAIRING, headers=JSON)
    done = await hass.config_entries.flow.async_configure(form["flow_id"], {"code": "ABCD-EFGH"})
    assert done["type"] is FlowResultType.CREATE_ENTRY


async def test_pairing_the_same_account_again_renews_its_credentials(hass, account, aioclient_mock) -> None:
    aioclient_mock.post(PAIR_URL, json={**PAIRING, "token": "UUSI-TESTONLY"}, headers=JSON)
    form = await _start(hass)
    done = await hass.config_entries.flow.async_configure(form["flow_id"], {"code": "ABCD-EFGH"})
    await hass.async_block_till_done()
    assert (done["type"], done["reason"]) == (FlowResultType.ABORT, "credentials_renewed")
    assert account.entry.data["token"] == "UUSI-TESTONLY"
    assert len(account.clients) == 2 and account.clients[0].stopped


async def test_a_refused_connection_asks_for_a_new_code(hass, account, aioclient_mock) -> None:
    account.client.auth_refused()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()

    aioclient_mock.post(PAIR_URL, json={**PAIRING, "account_id": 8}, headers=JSON)
    other = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "ABCD-EFGH"})
    assert (other["type"], other["reason"]) == (FlowResultType.ABORT, "wrong_account")
    assert account.entry.data == ENTRY_DATA

    account.client.auth_refused()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    aioclient_mock.clear_requests()
    aioclient_mock.post(PAIR_URL, json={**PAIRING, "token": "UUSI-TESTONLY"}, headers=JSON)
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {"code": "ABCD-EFGH"})
    await hass.async_block_till_done()
    assert (done["type"], done["reason"]) == (FlowResultType.ABORT, "reauth_successful")
    assert account.entry.data["token"] == "UUSI-TESTONLY"


@pytest.mark.parametrize(("status", "warned"), [(204, False), (401, False), (503, True)])
async def test_removing_the_integration_removes_the_credentials(
    hass, account, aioclient_mock, caplog, status, warned
) -> None:
    aioclient_mock.delete(PAIR_URL, status=status)
    assert await hass.config_entries.async_remove(account.entry.entry_id)
    await hass.async_block_till_done()
    assert account.client.stopped
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == "Bearer TOKEN-TESTONLY"
    assert ("did not confirm" in caplog.text) is warned


async def test_diagnostics_have_no_credentials_or_names(hass, account) -> None:
    await account.list(camera())
    text = json.dumps(await async_get_config_entry_diagnostics(hass, account.entry))
    assert '"detection": "moose"' in text
    for secret in ("TESTONLY", "rk-7", "Riihi", "Metsätie"):
        assert secret not in text


def test_texts_are_the_same_in_both_languages() -> None:
    def keys(value, path=""):
        return (
            {path}
            if isinstance(value, str)
            else {key for name, item in value.items() for key in keys(item, f"{path}.{name}")}
        )

    fi, en = (json.loads((ROOT / "translations" / f"{language}.json").read_text()) for language in ("fi", "en"))
    assert keys(fi) == keys(en)


def test_the_integration_only_reads() -> None:
    """It never publishes anything and never looks at other entities of the home."""
    source = "\n".join(path.read_text() for path in ROOT.rglob("*.py"))
    for call in (".publish(", ".will_set(", "states.async_all", "states.get("):
        assert call not in source, call
