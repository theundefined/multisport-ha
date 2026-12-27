"""API for MultiSport integration."""

from __future__ import annotations

import logging
import re

import httpx
import multisport_py
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from multisport_py import AuthenticationError, MultisportClient, MultisportError

_LOGGER = logging.getLogger(__name__)


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate that MultiSport rejected the username or password."""


def is_invalid_credentials(err: Exception) -> bool:
    """
    Tell whether logging in failed because of a wrong username or password.

    multisport-py 0.1.4 raises AuthenticationError also when the login server is down;
    only the message tells the cause. A rejected password gives HTTP 200 (the login
    form again) instead of a redirect. Newer versions have a dedicated exception.
    """
    if not isinstance(err, AuthenticationError):
        return False
    dedicated = getattr(multisport_py, "InvalidCredentialsError", None)
    if dedicated is not None:
        return isinstance(err, dedicated)
    return re.search(r"Unexpected status code (200|401)\b", str(err)) is not None


def describe_error(err: Exception) -> str:
    """Describe an error without the request URL, as it contains the card number."""
    if isinstance(err, httpx.HTTPStatusError):
        return f"HTTP {err.response.status_code}"
    # Timeouts have an empty message
    return str(err) or type(err).__name__


class MultisportApi:
    """A wrapper for the MultisportClient to handle blocking calls and authentication."""

    def __init__(self, hass: HomeAssistant, username: str, password: str) -> None:
        """Initialize the API wrapper."""
        self._hass = hass
        self._username = username
        self._password = password

    async def async_authenticate(self) -> MultisportClient:
        """
        Log in and return the client; the caller has to close it.

        Raises InvalidAuth if the credentials are wrong and CannotConnect if
        the login could not be completed for another reason.
        """
        _LOGGER.debug("Authenticating with MultiSport API")
        # The constructor of MultisportClient creates an SSL context, which is blocking.
        client = await self._hass.async_add_executor_job(self._blocking_create_client)
        try:
            await client.login()
        except Exception as err:
            await client.close()
            if is_invalid_credentials(err):
                raise InvalidAuth(
                    "MultiSport rejected the username or password"
                ) from err
            if not isinstance(err, (MultisportError, httpx.HTTPError)):
                _LOGGER.exception("Unexpected error during authentication")
            raise CannotConnect(
                f"Failed to log in to MultiSport: {describe_error(err)}"
            ) from err
        return client

    def _blocking_create_client(self) -> MultisportClient:
        """Create the MultisportClient instance in a blocking-safe way."""
        return MultisportClient(username=self._username, password=self._password)
