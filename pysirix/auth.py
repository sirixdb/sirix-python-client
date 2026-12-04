from asyncio import ensure_future, sleep
from threading import Timer

import httpx

from typing import Union, Awaitable, Optional

#: Seconds before expiry at which the access token is refreshed.
REFRESH_LEEWAY_SECONDS = 10


class Auth:
    """
    This class handles authentication for server access.

    The token response is treated as a bag of optional fields. A SirixDB server
    started with ``auth.mode=none`` answers ``POST /token`` with a principal that
    carries neither ``expires_in`` nor ``refresh_token`` nor ``token_type``, and
    authentication has to succeed against such a server too, so only
    ``access_token`` is relied upon -- and a server that sends nothing usable at
    all simply leaves the client unauthenticated, which is exactly right when
    authentication is disabled.
    """

    def __init__(
        self,
        username: str,
        password: str,
        client: Union[httpx.Client, httpx.AsyncClient],
        asynchronous: bool,
    ):
        """
        :param username: the username for this application.
        :param password: the password for this application.
        :param client: the ``httpx.Client`` or ``httpx.AsyncClient``
                        instance used for connecting to the server.
        :param asynchronous: whether or not this application is asynchronous.
        """
        self._username = username
        self._password = password
        self._asynchronous = asynchronous
        self._client = client
        self._token_data = {}
        self._timer = None

    def authenticate(self) -> Union[None, Awaitable[None]]:
        """
        Initial authentication for server access, using username and password.
        Access tokens are renewed in the background, when the server issued a
        token that expires.
        """
        if self._asynchronous:
            return self._async_authenticate()
        else:
            self._authenticate()

    def dispose(self):
        """
        Remove the authentication timer, if one was scheduled.

        A server that issues no expiry (``auth.mode=none``) schedules no refresh,
        so disposal has to be a no-op in that case rather than an error.
        """
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    @property
    def token_data(self) -> dict:
        """
        The token response, verbatim, with ``-`` replaced by ``_`` in the field
        names. Empty until :py:meth:`authenticate` has run.
        """
        return self._token_data

    def _authenticate(self):
        """
        Initial authentication, for synchronous, threaded applications.
        """
        resp = self._client.post("/token", json=self._credentials())
        resp.raise_for_status()
        self._handle_data(resp)

    async def _async_authenticate(self):
        """
        Initial authentication, for asynchronous applications.
        """
        resp = await self._client.post("/token", json=self._credentials())
        resp.raise_for_status()
        await self._async_handle_data(resp)

    def _credentials(self) -> dict:
        return {
            "username": self._username,
            "password": self._password,
            "grant_type": "password",
        }

    def _refresh(self):
        """
        Refresh the access token, using the refresh token. For synchronous, threaded applications.
        """
        refresh_token = self._token_data.get("refresh_token")
        if refresh_token is None:
            return
        resp = self._client.post("/token", json={"refresh_token": refresh_token})
        self._handle_data(resp)

    async def _async_refresh(self):
        """
        Refresh the access token, using the refresh token. For asynchronous applications.
        """
        refresh_token = self._token_data.get("refresh_token")
        if refresh_token is None:
            return
        resp = await self._client.post("/token", json={"refresh_token": refresh_token})
        await self._async_handle_data(resp)

    def _handle_data(self, resp):
        """
        Parse token data, and set a ``threading.Timer`` to refresh the access token
        again before it expires, if the server said when it expires.

        :param resp: the ``httpx.Response`` object.
        """
        self._store_token(resp)
        delay = self._refresh_delay()
        if delay is None:
            return
        self._timer = Timer(delay, self._refresh)
        self._timer.daemon = True
        self._timer.start()

    async def _async_handle_data(self, resp):
        """
        Parse token data, and create an asynchronous task to refresh the access
        token again before it expires, if the server said when it expires.

        :param resp: the ``httpx.Response`` object.
        """
        self._store_token(resp)
        if self._refresh_delay() is None:
            return
        self._timer = ensure_future(self._sleep_then_refresh())

    def _store_token(self, resp) -> None:
        """
        Record the token response and set the ``Authorization`` header from it.

        Only ``access_token`` is required; ``token_type`` defaults to ``Bearer``,
        which is what the server's JWT handler expects.
        """
        self._token_data = {k.replace("-", "_"): v for k, v in resp.json().items()}
        access_token = self._token_data.get("access_token")
        if access_token is None:
            return
        token_type = self._token_data.get("token_type") or "Bearer"
        self._client.headers["Authorization"] = f"{token_type} {access_token}"

    def _refresh_delay(self) -> Optional[float]:
        """
        How long to wait before refreshing, or ``None`` when no refresh is possible:
        the server issued no expiry, no refresh token, or an expiry that has already
        elapsed.
        """
        expires_in = self._token_data.get("expires_in")
        if expires_in is None or self._token_data.get("refresh_token") is None:
            return None
        try:
            delay = float(expires_in) - REFRESH_LEEWAY_SECONDS
        except (TypeError, ValueError):
            return None
        return delay if delay > 0 else None

    async def _sleep_then_refresh(self):
        """
        Helper function for :py:func:`_async_handle_data`.
        This method sleeps, then calls :py:func:`_async_refresh`
        shortly before the access token is set to expire.
        """
        delay = self._refresh_delay()
        if delay is None:
            return
        await sleep(delay)
        await self._async_refresh()
