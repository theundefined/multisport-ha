"""Fixtures: a fake MultiSport server; only HTTP is mocked, multisport-py runs for real."""

import httpx
import pytest
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.multisport.const import DOMAIN

SSO = "login.emultisport.pl"
API = "bam.benefitsystems.online"
LOGIN_FORM = f"""<form id="kc-form-login"
  action="https://{SSO}/realms/sso/login-actions/authenticate?session_code=x"></form>"""


class FakeMultisport:
    """Minimal login server and API, with switches for the failure modes."""

    def __init__(self) -> None:
        self.password = "secret"
        self.passwords_received: list[str] = []
        self.access_tokens: set[str] = set()
        self.refresh_tokens: set[str] = set()
        self.refreshes = 0
        self.history_ranges: list[tuple[str, str]] = []
        self.visits = [
            {
                "date": "14-01-2027",
                "time": "18:30",
                "facilityName": "Pool",
                "registrationMethod": "card",
            }
        ]
        # An exception, or a response to be returned by the given part of the server
        self.login_page_error: Exception | httpx.Response | None = None
        self.login_error: Exception | httpx.Response | None = None
        self.api_error: Exception | httpx.Response | None = None
        self.failing_card: str | None = None

    def expire_access_token(self) -> None:
        self.access_tokens.clear()

    def expire_session(self) -> None:
        self.access_tokens.clear()
        self.refresh_tokens.clear()

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == SSO and not path.endswith("/userinfo"):
            return self._handle_login(request, path.rsplit("/", 1)[-1])
        return self._handle_api(request, path)

    def _handle_login(self, request: httpx.Request, action: str) -> httpx.Response:
        if action == "auth":
            return self._fail(self.login_page_error) or httpx.Response(
                200, text=LOGIN_FORM
            )

        form = httpx.QueryParams(request.content.decode())
        if action == "authenticate":
            self.passwords_received.append(form["password"])
            if error := self._fail(self.login_error):
                return error
            if form["password"] != self.password:
                return httpx.Response(200, text=LOGIN_FORM)
            url = "https://app.kartamultisport.pl/#code=code"
            return httpx.Response(302, headers={"Location": url})

        assert action == "token"
        if form["grant_type"] == "refresh_token":
            self.refreshes += 1
            if form["refresh_token"] not in self.refresh_tokens:
                return httpx.Response(400, json={"error": "invalid_grant"})
        number = len(self.passwords_received) + self.refreshes
        tokens = {
            "access_token": f"access-{number}",
            "refresh_token": f"refresh-{number}",
        }
        self.access_tokens = {tokens["access_token"]}
        self.refresh_tokens = {tokens["refresh_token"]}
        return httpx.Response(200, json=tokens)

    def _handle_api(self, request: httpx.Request, path: str) -> httpx.Response:
        if error := self._fail(self.api_error):
            return error
        token = request.headers["Authorization"].removeprefix("Bearer ")
        if token not in self.access_tokens:
            return httpx.Response(401)
        if self.failing_card and f"/{self.failing_card}/" in path:
            return httpx.Response(500)
        if path.endswith("/userinfo"):
            return httpx.Response(200, json={"ms_products": [1001]})
        if path.endswith("/users"):
            holder = {"firstName": "Main", "lastName": "Holder"}
            return httpx.Response(
                200, json={"products": [{"id": "1001", "holder": holder}]}
            )
        if path.endswith("/relations"):
            holder = {"firstName": "Companion", "lastName": "Holder"}
            return httpx.Response(
                200, json={"items": [{"id": "1002", "holder": holder}]}
            )
        if path.endswith("/limits"):
            return httpx.Response(200, json={"remainingVisits": 4})
        assert path.endswith("/history")
        params = request.url.params
        self.history_ranges.append((params["dateFrom"], params["dateTo"]))
        # The companion card has not been used
        visits = self.visits if "/1001/" in path else []
        return httpx.Response(200, json=[{"visits": visits}] if visits else [])

    @staticmethod
    def _fail(error: Exception | httpx.Response | None) -> httpx.Response | None:
        if isinstance(error, Exception):
            raise error
        return error


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""
    yield


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    """Skip the delays between multisport-py's attempts to log in."""

    async def sleep(delay):
        pass

    class Asyncio:
        """Replaces only the module's own reference, not the global asyncio.sleep."""

        def __init__(self) -> None:
            self.sleep = sleep

    monkeypatch.setattr("multisport_py.client.asyncio", Asyncio())


@pytest.fixture
def server(httpx_mock) -> FakeMultisport:
    """Return the fake server."""
    server = FakeMultisport()
    httpx_mock.add_callback(server.handle, is_reusable=True, is_optional=True)
    return server


@pytest.fixture
async def entry(hass) -> MockConfigEntry:
    """Return a config entry that isn't set up yet."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="user@example.com",
        unique_id="user@example.com",
        data={CONF_USERNAME: "user@example.com", CONF_PASSWORD: "secret"},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def loaded_entry(hass, server, entry) -> MockConfigEntry:
    """Return a config entry that is set up."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
