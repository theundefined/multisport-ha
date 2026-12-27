"""Test setting up, updating and unloading the integration."""

from datetime import timedelta

import httpx
import pytest
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import CONF_PASSWORD, STATE_UNAVAILABLE
from homeassistant.core import State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.multisport.const import DOMAIN

REMAINING = "1001_remaining_visits"
LAST_VISIT = "1001_last_visit"
USED_TODAY = "1001_used_today"


def _state(hass, unique_id: str) -> State:
    """Return an entity's state; entity IDs depend on the Home Assistant version."""
    platform = "binary_sensor" if unique_id == USED_TODAY else "sensor"
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    return hass.states.get(entity_id)


async def _pass_time(hass, freezer, **kwargs) -> None:
    freezer.tick(timedelta(**kwargs))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def _reauth_flows(hass) -> list:
    return [
        flow
        for flow in hass.config_entries.flow.async_progress()
        if flow["context"]["source"] == SOURCE_REAUTH
    ]


async def test_entities(hass, server, loaded_entry) -> None:
    """Each card has its entities; their unique IDs must never change."""
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, loaded_entry.entry_id)
    assert {entity.unique_id for entity in entries} == {
        f"{card}_{key}"
        for card in ("1001", "1002")
        for key in ("remaining_visits", "last_visit", "last_updated", "used_today")
    }

    assert _state(hass, REMAINING).state == "4"
    last_visit = _state(hass, LAST_VISIT)
    assert last_visit.state == "Pool 14-01-2027 18:30"
    assert last_visit.attributes["place"] == "Pool"
    assert _state(hass, "1002_last_visit").state == "unknown"


async def test_unload_and_reload(hass, server, loaded_entry) -> None:
    """Unloading closes the client, and the entry can be set up again."""
    client = hass.data[DOMAIN][loaded_entry.entry_id].client
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED
    assert client.http_client.is_closed
    assert _state(hass, REMAINING).state == STATE_UNAVAILABLE

    assert await hass.config_entries.async_setup(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, REMAINING).state == "4"


async def test_wrong_password_at_setup(hass, server, entry, freezer) -> None:
    """A rejected password is sent once, and the user is asked for a new one."""
    server.password = "changed"
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass)) == 1

    for _ in range(5):
        await _pass_time(hass, freezer, hours=1)
    assert server.passwords_received == ["secret"]


async def test_password_changed_while_running(
    hass, server, loaded_entry, freezer
) -> None:
    """A changed password starts reauth, which restores the entities."""
    server.passwords_received.clear()
    server.password = "changed"
    server.expire_session()

    await _pass_time(hass, freezer, hours=1, seconds=5)
    assert _state(hass, REMAINING).state == STATE_UNAVAILABLE
    # Neither time nor the service may cause another login
    for _ in range(3):
        await _pass_time(hass, freezer, hours=1, seconds=5)
        await hass.services.async_call(DOMAIN, "force_update", blocking=True)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert server.passwords_received == ["secret"]

    (flow,) = _reauth_flows(hass)
    configure = hass.config_entries.flow.async_configure
    result = await configure(flow["flow_id"], {CONF_PASSWORD: "wrong"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    result = await configure(flow["flow_id"], {CONF_PASSWORD: "changed"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert loaded_entry.data == {
        "username": "user@example.com",
        "password": "changed",
    }
    assert _state(hass, REMAINING).state == "4"


@pytest.mark.parametrize("error", [httpx.ConnectError("no route"), httpx.Response(503)])
async def test_login_server_down_at_setup(hass, server, entry, freezer, error) -> None:
    """Setup is retried when the login server is down, without asking for a password."""
    server.login_page_error = error
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not _reauth_flows(hass)

    server.login_page_error = None
    await _pass_time(hass, freezer, minutes=1)
    assert entry.state is ConfigEntryState.LOADED


async def test_api_down_at_setup(hass, server, entry, monkeypatch) -> None:
    """The client is closed when setup fails after logging in."""
    clients = []
    original = httpx.AsyncClient.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        clients.append(self)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", init)
    server.api_error = httpx.Response(500)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert [client.is_closed for client in clients] == [True]


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (httpx.Response(500), "HTTP 500"),
        (httpx.ReadTimeout(""), "ReadTimeout"),
        (httpx.Response(200, text="<h1>Maintenance</h1>"), "Expecting value"),
    ],
)
async def test_outage(
    hass, server, loaded_entry, freezer, caplog, error, message
) -> None:
    """During an outage entities are unavailable; it's logged briefly and only once."""
    caplog.clear()
    server.api_error = error
    for _ in range(3):
        await _pass_time(hass, freezer, hours=1, seconds=5)
        assert _state(hass, REMAINING).state == STATE_UNAVAILABLE
    errors = [record for record in caplog.records if record.levelname == "ERROR"]
    assert len(errors) == 1
    assert message in errors[0].getMessage()
    assert errors[0].exc_info is None
    assert not _reauth_flows(hass)

    server.api_error = None
    await _pass_time(hass, freezer, hours=1, seconds=5)
    assert _state(hass, REMAINING).state == "4"


async def test_login_server_down_while_running(
    hass, server, loaded_entry, freezer
) -> None:
    """A login server failure after the session expires is not a wrong password."""
    server.expire_session()
    server.login_error = httpx.Response(503)
    await _pass_time(hass, freezer, hours=1, seconds=5)
    assert _state(hass, REMAINING).state == STATE_UNAVAILABLE
    assert not _reauth_flows(hass)

    server.login_error = None
    await _pass_time(hass, freezer, hours=1, seconds=5)
    assert _state(hass, REMAINING).state == "4"


async def test_expired_session(hass, server, loaded_entry, freezer) -> None:
    """An expired session is renewed during the update."""
    server.expire_access_token()
    await _pass_time(hass, freezer, hours=1, seconds=5)
    assert _state(hass, REMAINING).state == "4"
    assert server.passwords_received == ["secret"]

    server.expire_session()
    await _pass_time(hass, freezer, hours=1, seconds=5)
    assert _state(hass, REMAINING).state == "4"
    assert server.passwords_received == ["secret", "secret"]


async def test_card_number_is_not_logged(
    hass, server, loaded_entry, freezer, caplog
) -> None:
    """The message of a failed request contains the URL, and so the card number."""
    caplog.clear()
    server.failing_card = "1001"
    await _pass_time(hass, freezer, hours=1, seconds=5)

    logged = [r.getMessage() for r in caplog.records if r.name.startswith("custom_")]
    assert any("HTTP 500" in message for message in logged)
    assert not any("1001" in message for message in logged)


async def test_force_update_with_two_accounts(hass, server, loaded_entry) -> None:
    """The service updates all accounts, and works after removing one of them."""
    other = MockConfigEntry(
        domain=DOMAIN,
        unique_id="other@example.com",
        data={"username": "other@example.com", "password": "secret"},
    )
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    await hass.async_block_till_done()

    async def updated() -> set[str]:
        before = {
            entry_id: coordinator.last_updated_time
            for entry_id, coordinator in hass.data[DOMAIN].items()
        }
        await hass.services.async_call(DOMAIN, "force_update", blocking=True)
        return {
            entry_id
            for entry_id, coordinator in hass.data[DOMAIN].items()
            if coordinator.last_updated_time != before[entry_id]
        }

    assert await updated() == {loaded_entry.entry_id, other.entry_id}

    assert await hass.config_entries.async_unload(other.entry_id)
    # Unloaded, as repeated updates are debounced
    assert await hass.config_entries.async_reload(loaded_entry.entry_id)
    assert await updated() == {loaded_entry.entry_id}

    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "force_update", blocking=True)


async def test_zero_update_interval(hass, server, entry) -> None:
    """An interval of 0 saved by an earlier version doesn't flood the server."""
    hass.config_entries.async_update_entry(entry, options={"update_interval": 0})
    assert await hass.config_entries.async_setup(entry.entry_id)
    interval = hass.data[DOMAIN][entry.entry_id].update_interval
    assert interval == timedelta(minutes=1)


async def test_used_today_in_local_time(hass, server, entry, freezer) -> None:
    """'Today' is a day in Home Assistant's time zone, not in the system's (UTC)."""
    freezer.move_to("2027-01-13T23:30:00Z")  # 14 January, 00:30 in Warsaw
    server.visits[0]["time"] = "00:10"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert dt_util.now().day == 14
    assert _state(hass, USED_TODAY).state == "on"
    assert set(server.history_ranges) == {("2026-12-15", "2027-01-14")}


async def test_used_today_turns_off_at_midnight(hass, server, entry, freezer) -> None:
    """The sensor doesn't wait for the next update to notice a new day."""
    freezer.move_to("2027-01-14T22:30:00Z")  # 23:30 in Warsaw
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, USED_TODAY).state == "on"

    updates = len(server.history_ranges)
    await _pass_time(hass, freezer, minutes=30, seconds=1)
    assert len(server.history_ranges) == updates
    assert _state(hass, USED_TODAY).state == "off"
