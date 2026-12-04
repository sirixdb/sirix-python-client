"""
Conformance: the token endpoint and what pysirix may assume about its response.

The token response is a Keycloak passthrough, so SirixDB does not reshape it and
does not promise any field but ``access_token``. A server started with
``auth.mode=none`` -- the local-development path the server's own quickstart
documents as the fastest -- returns a principal with nothing else in it. pysirix
must authenticate against that rather than raise.
"""
import json

import httpx
import pytest

import pysirix
from pysirix import DBType
from pysirix.auth import REFRESH_LEEWAY_SECONDS, Auth

from .conftest import KEYCLOAK_TOKEN, NONE_AUTH_TOKEN, RecordingServer, run_async


# ------------------------------------------------------------------ PY-090..092


def test_py090_authenticates_against_none_auth_server(make_mock_sirix):
    """
    PY-090: a token response with only `access_token` must authenticate.

    Regression: the refresh timer used to read `token_data['expires_in']`
    unconditionally, so `sirix_sync` raised KeyError before returning and the whole
    `auth.mode=none` path was unreachable from Python.
    """
    server = RecordingServer(token=NONE_AUTH_TOKEN)
    sirix = make_mock_sirix(server)
    assert sirix._auth.token_data == NONE_AUTH_TOKEN


def test_py090_async_authenticates_against_none_auth_server():
    """PY-090: the asynchronous path has the same bug surface, and must not raise."""
    server = RecordingServer(token=NONE_AUTH_TOKEN)

    async def action(sirix):
        return sirix._auth.token_data

    assert run_async(server, action) == NONE_AUTH_TOKEN


def test_py090_none_auth_session_can_make_requests(make_mock_sirix):
    """PY-090: and the session that results is usable, not merely constructed."""
    server = RecordingServer(token=NONE_AUTH_TOKEN, json_body={"databases": []})
    sirix = make_mock_sirix(server)
    assert sirix.get_info() == []


def test_py091_no_refresh_is_scheduled_without_an_expiry(make_mock_sirix):
    """PY-091: nothing to count down to means no timer."""
    server = RecordingServer(token=NONE_AUTH_TOKEN)
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer is None


def test_py091_refresh_is_scheduled_when_the_token_expires(make_mock_sirix):
    """PY-091: a Keycloak token does get a refresh timer, shortly before expiry."""
    server = RecordingServer(token=KEYCLOAK_TOKEN)
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer is not None
    assert sirix._auth._timer.interval == (
        KEYCLOAK_TOKEN["expires_in"] - REFRESH_LEEWAY_SECONDS
    )
    sirix.dispose()


def test_py091_no_refresh_is_scheduled_without_a_refresh_token(make_mock_sirix):
    """PY-091: an expiry with no refresh token cannot be acted on either."""
    server = RecordingServer(token={"access_token": "a", "expires_in": 3600})
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer is None


@pytest.mark.parametrize("expiry", [0, -1])
def test_py091_already_elapsed_expiry_schedules_nothing(make_mock_sirix, expiry):
    """PY-091: an elapsed expiry must not schedule a refresh loop."""
    server = RecordingServer(
        token={"access_token": "a", "refresh_token": "r", "expires_in": expiry}
    )
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer is None


@pytest.mark.parametrize("expiry", ["soon", "nan"])
def test_py091_unparsable_expiry_schedules_nothing(make_mock_sirix, expiry):
    """PY-091: a passthrough field is whatever Keycloak sent; it may not be a number."""
    server = RecordingServer(
        token={"access_token": "a", "refresh_token": "r", "expires_in": expiry}
    )
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer is None


def test_py092_missing_token_type_defaults_to_bearer(make_mock_sirix):
    """PY-092: the server's JWT handler expects a Bearer token."""
    server = RecordingServer(token=NONE_AUTH_TOKEN, json_body={"databases": []})
    sirix = make_mock_sirix(server)
    sirix.get_info()
    assert server.sent("GET", "/")[0].headers["Authorization"] == "Bearer access"


def test_py092_token_type_is_honoured_when_given(make_mock_sirix):
    """
    PY-092: a token type the server did send is used verbatim.

    Asserted with a type that is *not* the default, because "Bearer" cannot tell
    "the server's value was used" apart from "the default was substituted" --
    mutation testing found exactly that hole here, where the assertion used the
    Keycloak fixture whose token type is already Bearer.
    """
    server = RecordingServer(
        token={"access_token": "access", "token_type": "DPoP"},
        json_body={"databases": []},
    )
    sirix = make_mock_sirix(server)
    sirix.get_info()
    assert server.sent("GET", "/")[0].headers["Authorization"] == "DPoP access"


@pytest.mark.parametrize("asynchronous", [False, True])
def test_py090_missing_access_token_fails_authentication(make_mock_sirix, asynchronous):
    """PY-090: access_token is required; an empty response is no successful login."""
    server = RecordingServer(token={})

    async def action(sirix):
        pytest.fail("authentication must fail before returning a session")

    with pytest.raises(KeyError, match="access_token"):
        if asynchronous:
            run_async(server, action)
        else:
            make_mock_sirix(server)
    assert len(server.requests) == 1


@pytest.mark.parametrize("asynchronous", [False, True])
def test_py090_missing_access_token_fails_refresh(make_mock_sirix, asynchronous):
    """PY-090: refresh responses require the same access token as initial responses."""
    server = RecordingServer(token={"access_token": "a", "refresh_token": "r"})

    async def action(sirix):
        server.token = {}
        await sirix._auth._async_refresh()

    if asynchronous:
        with pytest.raises(KeyError, match="access_token"):
            run_async(server, action)
    else:
        sirix = make_mock_sirix(server)
        server.token = {}
        with pytest.raises(KeyError, match="access_token"):
            sirix._auth._refresh()
        sirix.dispose()
    assert len(server.sent("POST", "/token")) == 2


# ------------------------------------------------------------------ PY-093..094


def test_py093_refresh_uses_the_refresh_token(make_mock_sirix):
    """PY-093: a refresh posts the refresh token to /token."""
    import json

    server = RecordingServer(token=KEYCLOAK_TOKEN)
    sirix = make_mock_sirix(server)
    sirix.dispose()
    sirix._auth._refresh()
    bodies = [json.loads(r.content) for r in server.sent("POST", "/token")]
    assert bodies[0]["username"] == "admin"
    assert bodies[1] == {"refresh_token": "refresh"}
    sirix.dispose()


def test_py093_refresh_without_a_refresh_token_is_a_no_op(make_mock_sirix):
    """PY-093: there is nothing to refresh with, so no doomed request goes out."""
    server = RecordingServer(token=NONE_AUTH_TOKEN)
    sirix = make_mock_sirix(server)
    sirix._auth._refresh()
    assert len(server.sent("POST", "/token")) == 1


def test_py094_dispose_without_a_timer_is_safe(make_mock_sirix):
    """PY-094: disposal must not depend on a refresh having been scheduled."""
    server = RecordingServer(token=NONE_AUTH_TOKEN)
    sirix = make_mock_sirix(server)
    sirix.dispose()
    sirix.dispose()


def test_py094_dispose_cancels_a_scheduled_refresh(make_mock_sirix):
    """PY-094: and it does cancel the timer when there is one."""
    server = RecordingServer(token=KEYCLOAK_TOKEN)
    sirix = make_mock_sirix(server)
    timer = sirix._auth._timer
    sirix.dispose()
    assert timer.finished.is_set()
    assert sirix._auth._timer is None


def test_py090_credentialless_session_skips_the_token_endpoint():
    """
    PY-090: with no credentials at all, there is nothing to exchange.

    An `auth.mode=none` server accepts every request unauthenticated, so a caller
    that supplies no username or password must not be forced through /token.
    """
    server = RecordingServer(json_body={"databases": []})
    with httpx.Client(
        base_url="http://sirix.test", transport=httpx.MockTransport(server)
    ) as client:
        sirix = pysirix.sirix_sync(client=client)
        assert sirix.get_info() == []
    assert server.sent("POST", "/token") == []


def test_py090_async_credentialless_session_skips_the_token_endpoint():
    """PY-090: the asynchronous entry point behaves the same."""
    import asyncio

    server = RecordingServer(json_body={"databases": []})

    async def go():
        async with httpx.AsyncClient(
            base_url="http://sirix.test", transport=httpx.MockTransport(server)
        ) as client:
            sirix = await pysirix.sirix_async(client=client)
            return await sirix.get_info()

    assert asyncio.run(go()) == []
    assert server.sent("POST", "/token") == []


# ------------------------------------------------------------------ PY-135..137


def test_py135_token_request_body_is_the_password_grant(make_mock_sirix):
    """
    PY-135: the credentials and the grant type the server's /token expects.

    Nothing asserted this body before, so a mutant that stopped sending the
    password, or renamed `grant_type`, left the suite green.
    """
    server = RecordingServer()
    make_mock_sirix(server, username="user", password="secret")
    body = json.loads(server.only("POST", "/token").content)
    assert body == {
        "username": "user",
        "password": "secret",
        "grant_type": "password",
    }


def test_py136_hyphenated_token_fields_are_normalised(make_mock_sirix):
    """
    PY-136: a server that hyphenates its token fields is still understood.

    The field names are normalised to underscores on the way in, so the refresh
    machinery can look them up under one spelling. Without the normalisation a
    hyphenated `expires-in` would schedule no refresh at all, silently.
    """
    server = RecordingServer(
        token={
            "access-token": "access",
            "refresh-token": "refresh",
            "token-type": "Bearer",
            "expires-in": 600,
        }
    )
    sirix = make_mock_sirix(server)
    assert sirix._auth.token_data["access_token"] == "access"
    assert sirix._auth.token_data["refresh_token"] == "refresh"
    assert sirix._client.client.headers["Authorization"] == "Bearer access"
    # And the normalised expiry is what the refresh timer reads.
    assert sirix._auth._timer is not None
    sirix.dispose()


def test_py137_refresh_is_scheduled_one_leeway_before_expiry(make_mock_sirix):
    """
    PY-137: the delay is the expiry minus the leeway, exactly.

    Pinning the arithmetic rather than "a timer exists" is what makes the leeway
    constant meaningful -- otherwise it could be any value at all.
    """
    server = RecordingServer(
        token={"access_token": "a", "refresh_token": "r", "expires_in": 600}
    )
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer.interval == 600 - REFRESH_LEEWAY_SECONDS
    sirix.dispose()


@pytest.mark.parametrize("expiry", [1, REFRESH_LEEWAY_SECONDS])
@pytest.mark.parametrize("refresh", [False, True])
def test_py137_short_lifetime_refreshes_before_expiry(make_mock_sirix, expiry, refresh):
    """PY-137: even a one-second token needs a positive wait shorter than its lifetime."""
    token = {"access_token": "a", "refresh_token": "r", "expires_in": expiry}
    server = RecordingServer(token=token if not refresh else KEYCLOAK_TOKEN)
    sirix = make_mock_sirix(server)
    try:
        if refresh:
            sirix.dispose()
            server.token = token
            sirix._auth._refresh()
        assert sirix._auth._timer is not None
        assert 0 < sirix._auth._timer.interval < expiry
    finally:
        sirix.dispose()


@pytest.mark.parametrize("expiry", [1, REFRESH_LEEWAY_SECONDS])
@pytest.mark.parametrize("refresh", [False, True])
def test_py137_async_short_lifetime_refreshes_before_expiry(monkeypatch, expiry, refresh):
    """PY-137: async initial and renewed short-lived tokens also wait before expiry."""
    import asyncio
    import pysirix.auth as auth_module

    slept = []

    async def wait(delay):
        slept.append(delay)
        await asyncio.Future()

    monkeypatch.setattr(auth_module, "sleep", wait)
    token = {"access_token": "a", "refresh_token": "r", "expires_in": expiry}
    server = RecordingServer(token=token if not refresh else KEYCLOAK_TOKEN)

    async def action(sirix):
        if refresh:
            sirix.dispose()
            server.token = token
            await sirix._auth._async_refresh()
        await asyncio.sleep(0)
        assert len(slept) == 1
        assert 0 < slept[0] < expiry

    run_async(server, action)


def test_py137_one_second_past_the_leeway_does_schedule(make_mock_sirix):
    """PY-137: the other side of the same boundary."""
    server = RecordingServer(
        token={
            "access_token": "a",
            "refresh_token": "r",
            "expires_in": REFRESH_LEEWAY_SECONDS + 1,
        }
    )
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer is not None
    assert sirix._auth._timer.interval == 1
    sirix.dispose()


def test_py137_the_refresh_timer_is_a_daemon(make_mock_sirix):
    """
    PY-137: a non-daemon timer would keep the interpreter alive at exit.

    An hour-long token would hang a script that forgot to call `dispose()` for up
    to an hour, with no output and nothing to interrupt.
    """
    server = RecordingServer()
    sirix = make_mock_sirix(server)
    assert sirix._auth._timer.daemon is True
    sirix.dispose()


def test_py093_async_refresh_posts_the_refresh_token(server):
    """
    PY-093: the asynchronous refresh path, which the synchronous tests never
    reach -- it is a coroutine on an event loop rather than a thread.
    """

    async def action(sirix):
        await sirix._auth._async_refresh()
        return sirix

    run_async(server, action)
    token_posts = server.sent("POST", "/token")
    assert len(token_posts) == 2, "authenticate, then refresh"
    assert json.loads(token_posts[-1].content) == {"refresh_token": "refresh"}


def test_py093_async_refresh_without_a_refresh_token_is_a_no_op(server):
    """PY-093: and it makes no request when there is nothing to refresh with."""
    server.token = NONE_AUTH_TOKEN

    async def action(sirix):
        await sirix._auth._async_refresh()

    run_async(server, action)
    assert len(server.sent("POST", "/token")) == 1


def test_py091_async_no_refresh_is_scheduled_without_an_expiry(server):
    """PY-091: the asynchronous scheduler makes the same decision as the timer."""
    server.token = NONE_AUTH_TOKEN

    async def action(sirix):
        return sirix._auth._timer

    assert run_async(server, action) is None


def test_py091_async_refresh_is_scheduled_when_the_token_expires(server):
    """PY-091: and schedules a task when the server said when the token expires."""

    async def action(sirix):
        timer = sirix._auth._timer
        assert timer is not None
        sirix.dispose()
        return timer

    task = run_async(server, action)
    assert task.cancelled() or task.done()


def test_token_data_is_empty_before_authentication():
    """
    `token_data` is a mapping from the start, so a caller can read it without
    first checking whether authentication has happened.
    """
    client = httpx.Client(base_url="http://sirix.test")
    auth = Auth("admin", "admin", client, False)
    assert auth.token_data == {}
    assert auth.token_data.get("access_token") is None
    client.close()


def _drive_async_refresh_task(monkeypatch, token):
    """
    Run the scheduled refresh coroutine to completion without waiting for it.

    ``Auth`` is driven directly rather than through ``Sirix``: authenticating
    schedules this same coroutine as a background task, and with the delay
    removed that task would race the test. Returns the delays waited for and the
    requests the server saw.
    """
    import asyncio

    import pysirix.auth as auth_module

    slept = []

    async def no_sleep(delay):
        slept.append(delay)

    monkeypatch.setattr(auth_module, "sleep", no_sleep)
    server = RecordingServer(token=token)

    async def go():
        async with httpx.AsyncClient(
            base_url="http://sirix.test", transport=httpx.MockTransport(server)
        ) as client:
            auth = Auth("admin", "admin", client, False)
            resp = client.build_request("POST", "/token")
            auth._store_token(await client.send(resp))
            await auth._sleep_then_refresh()

    asyncio.run(go())
    return slept, server


def test_py093_the_async_refresh_task_actually_refreshes(monkeypatch):
    """
    PY-093: the scheduled coroutine does refresh, rather than merely existing.

    What is asserted is that it waits for the computed delay and then sends a
    refresh carrying the refresh token -- a mutant that dropped either half left
    the suite green, because the task was only ever checked for existence.
    """
    slept, server = _drive_async_refresh_task(
        monkeypatch, {"access_token": "a", "refresh_token": "r", "expires_in": 600}
    )
    assert slept[0] == 600 - REFRESH_LEEWAY_SECONDS, "waited for the computed delay"
    token_posts = server.sent("POST", "/token")
    assert len(token_posts) == 2, "the initial token request, then the refresh"
    assert json.loads(token_posts[-1].content) == {"refresh_token": "r"}
    # The refreshed token carries an expiry too, so the next refresh is scheduled
    # from it: the loop keeps going rather than refreshing exactly once.
    assert len(slept) == 2


def test_py093_the_async_refresh_task_does_nothing_when_nothing_expires(monkeypatch):
    """PY-093: and it neither waits nor refreshes when there is no expiry."""
    slept, server = _drive_async_refresh_task(monkeypatch, NONE_AUTH_TOKEN)
    assert slept == []
    assert len(server.sent("POST", "/token")) == 1
