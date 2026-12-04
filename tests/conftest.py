"""
Shared fixtures.

Two kinds of test live side by side here:

* **Conformance tests** (``test_conformance_*.py``) assert the request pysirix puts
  on the socket against ``CONFORMANCE.md``, using ``httpx.MockTransport``. They
  need no server, so they run everywhere and are the suite that keeps CI meaningful
  when no server is available.
* **Integration tests** assert behaviour against a real SirixDB (``test.sh``). They
  are skipped, not failed, when no server answers, so a developer without Docker
  still gets a useful run.
"""
import asyncio
import os

import httpx
import pytest

BASE_URL = os.environ.get("SIRIX_TEST_URL", "http://localhost:9443")

#: A token response in the shape a Keycloak-backed server returns.
KEYCLOAK_TOKEN = {
    "access_token": "access",
    "refresh_token": "refresh",
    "token_type": "Bearer",
    "expires_in": 3600,
    "refresh_expires_in": 1800,
    "scope": "email profile",
}

#: The token response a server started with ``auth.mode=none`` returns: no expiry,
#: no refresh token, no token type. Reproduces the ``KeyError: 'expires_in'`` that
#: made the documented "fastest" quickstart path unusable from Python.
NONE_AUTH_TOKEN = {"access_token": "access"}


class RecordingServer:
    """
    A mock SirixDB that answers ``/token`` and records every other request, so a
    test can assert on the exact request the client built.
    """

    def __init__(
        self,
        token=None,
        status_code: int = 200,
        body: str = "{}",
        headers=None,
        json_body=None,
    ):
        self.token = KEYCLOAK_TOKEN if token is None else token
        self.status_code = status_code
        self.body = body
        self.headers = headers or {}
        self.json_body = json_body
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            self.requests.append(request)
            return httpx.Response(200, json=self.token)
        self.requests.append(request)
        if self.json_body is not None:
            return httpx.Response(
                self.status_code, json=self.json_body, headers=self.headers
            )
        return httpx.Response(
            self.status_code, text=self.body, headers=self.headers
        )

    def sent(self, method: str, path: str = None):
        """Every recorded request with this method (and path, when given)."""
        return [
            r
            for r in self.requests
            if r.method == method and (path is None or r.url.path == path)
        ]

    def only(self, method: str, path: str = None) -> httpx.Request:
        """The single recorded request with this method, or a clear failure."""
        matches = self.sent(method, path)
        assert len(matches) == 1, (
            f"expected exactly one {method} {path or ''}, got "
            f"{[(r.method, str(r.url)) for r in self.requests]}"
        )
        return matches[0]

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]


@pytest.fixture
def server():
    """A recording mock server with a Keycloak-shaped token response."""
    return RecordingServer()


@pytest.fixture
def mock_sirix(server):
    """
    A synchronous ``Sirix`` wired to the recording mock server.

    Yields ``(server, sirix)``; the factory form below is for tests that need to
    choose the server's answers.
    """
    import pysirix

    client = httpx.Client(
        base_url="http://sirix.test", transport=httpx.MockTransport(server)
    )
    sirix = pysirix.sirix_sync("admin", "admin", client)
    yield server, sirix
    sirix.dispose()
    client.close()


@pytest.fixture
def make_mock_sirix():
    """Factory for a synchronous ``Sirix`` on a caller-configured mock server."""
    import pysirix

    opened = []

    def make(server: RecordingServer, **kwargs):
        client = httpx.Client(
            base_url="http://sirix.test", transport=httpx.MockTransport(server)
        )
        opened.append(client)
        sirix = pysirix.sirix_sync(kwargs.pop("username", "admin"),
                                   kwargs.pop("password", "admin"), client)
        return sirix

    yield make
    for client in opened:
        client.close()


def run_async(server: RecordingServer, action, username="admin", password="admin"):
    """
    Run ``action(sirix)`` against an asynchronous ``Sirix`` on ``server``.

    A plain function rather than a fixture, so it works with any pytest-asyncio
    version and needs no event-loop plumbing in the tests themselves.
    """
    import pysirix

    async def go():
        async with httpx.AsyncClient(
            base_url="http://sirix.test", transport=httpx.MockTransport(server)
        ) as client:
            sirix = await pysirix.sirix_async(username, password, client)
            try:
                return await action(sirix)
            finally:
                sirix.dispose()

    return asyncio.run(go())


def server_available() -> bool:
    """Whether a SirixDB answers at the integration-test URL."""
    try:
        with httpx.Client(base_url=BASE_URL, timeout=2.0) as client:
            return client.get("/health").status_code == 200
    except httpx.HTTPError:
        return False


requires_server = pytest.mark.skipif(
    not server_available(),
    reason=f"no SirixDB at {BASE_URL}; start one with `bash test.sh`",
)
