"""Test the MultiSport config flow."""

import httpx
import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from custom_components.multisport.const import DOMAIN

USER_INPUT = {"username": "user@example.com", "password": "secret"}


async def _submit(hass, user_input):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def test_create_entry(hass, server) -> None:
    """A successful login creates an entry."""
    result = await _submit(hass, USER_INPUT)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "user@example.com"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == "user@example.com"


async def test_wrong_password(hass, server) -> None:
    """A wrong password is reported as such and can be corrected."""
    result = await _submit(hass, {**USER_INPUT, "password": "wrong"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert server.passwords_received == ["wrong"]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "failure",
    [
        {"login_page_error": httpx.ConnectError("no route")},
        {"login_page_error": httpx.Response(503)},
        {"login_error": httpx.Response(503)},
        {"login_error": httpx.ReadTimeout("")},
    ],
)
async def test_server_failure(hass, server, failure) -> None:
    """A server failure is not reported as a wrong password."""
    vars(server).update(failure)
    result = await _submit(hass, USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


@pytest.mark.parametrize("username", ["user@example.com", "User@Example.com "])
async def test_duplicate(hass, server, entry, username) -> None:
    """The same account can't be added twice; no login is needed to tell."""
    result = await _submit(hass, {**USER_INPUT, "username": username})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert server.passwords_received == []


async def test_clients_are_closed(hass, server, monkeypatch) -> None:
    """Checking the credentials doesn't leave open connections."""
    clients = []
    original = httpx.AsyncClient.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        clients.append(self)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", init)
    result = await _submit(hass, USER_INPUT)
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)

    assert len(clients) == 2  # The form and the entry
    assert all(client.is_closed for client in clients)


async def test_options_after_zero_interval(hass, server, entry) -> None:
    """An interval of 0 saved by an earlier version is not suggested again."""
    hass.config_entries.async_update_entry(entry, options={"update_interval": 0})
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["data_schema"]({}) == {"update_interval": 1}


async def test_options(hass, server, loaded_entry) -> None:
    """The update interval can be changed, but not to zero."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["data_schema"]({}) == {"update_interval": 60}

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"], {"update_interval": 0}
        )

    updates = len(server.history_ranges)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"update_interval": 5}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    coordinator = hass.data[DOMAIN][loaded_entry.entry_id]
    assert coordinator.update_interval.total_seconds() == 300
    # Updated at once; otherwise the new interval would wait for the old one to pass
    assert len(server.history_ranges) > updates
