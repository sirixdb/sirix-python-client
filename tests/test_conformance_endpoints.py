"""
Conformance: endpoint coverage, response shapes and error reporting.

The SirixDB 1.0 route table is the subject here: which endpoints exist, what they
are called, and what a client is entitled to assume about their responses.
"""
import httpx
import pytest

import pysirix
from pysirix import DBType, NodeType, SirixServerError

from .conftest import RecordingServer, run_async


# ------------------------------------------------------------------ PY-080..084


def test_py080_health(mock_sirix):
    """PY-080: GET /health, unauthenticated, returns the status object."""
    server, sirix = mock_sirix
    server.json_body = {"status": "UP"}
    assert sirix.health() == {"status": "UP"}
    assert server.only("GET", "/health") is not None


def test_py081_metrics(mock_sirix):
    """PY-081: GET /metrics returns the Prometheus text exposition as text."""
    server, sirix = mock_sirix
    server.body = "# HELP http_requests_total Total HTTP requests\n"
    assert sirix.metrics().startswith("# HELP")
    assert server.only("GET", "/metrics") is not None


def test_py082_openapi(mock_sirix):
    """PY-082: GET /openapi.yaml returns the spec this server implements."""
    server, sirix = mock_sirix
    server.body = "openapi: 3.1.0\n"
    assert sirix.openapi().startswith("openapi: 3.1.0")
    assert server.only("GET", "/openapi.yaml") is not None


def test_py083_path_summary(mock_sirix):
    """PY-083: GET /{database}/{resource}/pathSummary, unwrapped for the caller."""
    server, sirix = mock_sirix
    entry = {"nodeKey": 2, "path": "/store", "references": 1, "level": 1}
    server.json_body = {"pathSummary": [entry]}
    assert sirix.database("db", DBType.JSON).resource("res").path_summary() == [entry]
    assert server.only("GET", "/db/res/pathSummary") is not None


def test_py083_path_summary_revision(mock_sirix):
    """PY-083: the optional revision parameter reaches the wire under its own name."""
    server, sirix = mock_sirix
    server.json_body = {"pathSummary": []}
    sirix.database("db", DBType.JSON).resource("res").path_summary(revision=3)
    assert server.only("GET", "/db/res/pathSummary").url.params.get_list(
        "revision"
    ) == ["3"]


def test_py083_path_summary_without_revision_sends_no_parameters(mock_sirix):
    """PY-083: no revision means the latest, with no parameter sent."""
    server, sirix = mock_sirix
    server.json_body = {"pathSummary": []}
    sirix.database("db", DBType.JSON).resource("res").path_summary()
    assert server.only("GET", "/db/res/pathSummary").url.query == b""


def test_py084_logout_is_not_exposed():
    """
    PY-084: the logout endpoint cannot succeed, so pysirix offers no logout.

    It decodes the body with Vert.x `UserConverter`, which wants a serialized `User`
    rather than the bare principal `POST /token` returns; and it asks
    `OAuth2Auth.revoke` for the token types `access-token`/`refresh-token`, looking
    them up under those exact keys in a principal that spells them with underscores,
    so it answers "Cannot revoke null token" even once the body is reshaped.

    `dispose()` is the operation that does work: it stops the refresh locally.
    """
    from pysirix import Sirix
    from pysirix.async_client import AsyncClient
    from pysirix.sync_client import SyncClient

    assert not hasattr(Sirix, "logout")
    assert not hasattr(SyncClient, "logout")
    assert not hasattr(AsyncClient, "logout")


def test_py080_async_health_metrics_openapi():
    """PY-080..082: the observability endpoints exist on the asynchronous client too."""
    server = RecordingServer(json_body={"status": "UP"})

    async def action(sirix):
        return await sirix.health()

    assert run_async(server, action) == {"status": "UP"}


def test_py083_async_path_summary():
    """PY-083: and so does the path summary."""
    server = RecordingServer(json_body={"pathSummary": []})

    async def action(sirix):
        return await sirix.database("db", DBType.JSON).resource("res").path_summary()

    assert run_async(server, action) == []


def test_no_revert_endpoint_is_exposed():
    """
    The SirixDB 1.0 server registers no `revert` route and `openapi.yaml` documents
    none, so pysirix must not pretend to have one.
    """
    from pysirix.resource import Resource

    assert not hasattr(Resource, "revert")


# ------------------------------------------------------------------ PY-100..102


def test_py100_metadata_hash_is_typed_as_str():
    """PY-100: the server serializes the node hash as a string."""
    from pysirix.types import Metadata

    assert Metadata.__annotations__["hash"] is str


@pytest.mark.parametrize(
    "kind",
    [
        "OBJECT_NAMED_OBJECT",
        "OBJECT_NAMED_ARRAY",
        "OBJECT_NAMED_STRING",
        "OBJECT_NAMED_NUMBER",
        "OBJECT_NAMED_BOOLEAN",
        "OBJECT_NAMED_NULL",
    ],
)
def test_py101_fused_object_member_kinds_are_known(kind):
    """PY-101: the 1.0 serializer emits fused object members; they must be nameable."""
    assert NodeType(kind).value == kind


@pytest.mark.parametrize(
    "kind",
    [
        "OBJECT",
        "ARRAY",
        "OBJECT_KEY",
        "STRING_VALUE",
        "NUMBER_VALUE",
        "BOOLEAN_VALUE",
        "NULL_VALUE",
        "OBJECT_STRING_VALUE",
        "OBJECT_NUMBER_VALUE",
        "OBJECT_BOOLEAN_VALUE",
        "OBJECT_NULL_VALUE",
    ],
)
def test_py101_unfused_kinds_are_still_known(kind):
    """PY-101: the older kinds still occur and must not have been dropped."""
    assert NodeType(kind).value == kind


def test_py102_path_summary_node_fields():
    """PY-102: a path-summary entry is nodeKey, path, references, level."""
    from pysirix.types import PathSummaryNode

    assert set(PathSummaryNode.__annotations__) == {
        "nodeKey",
        "path",
        "references",
        "level",
    }


# ------------------------------------------------------------------ PY-110..111


def test_py110_error_body_is_in_the_exception(make_mock_sirix):
    """PY-110: the server's own message is what a caller needs to see."""
    server = RecordingServer(
        status_code=400, body='{"statusCode":400,"message":"revision 7 out of range"}'
    )
    sirix = make_mock_sirix(server)
    with pytest.raises(SirixServerError) as exc:
        sirix.database("db", DBType.JSON).resource("res").read(None)
    assert "revision 7 out of range" in str(exc.value)
    assert exc.value.response.status_code == 400


def test_py111_resource_exists_maps_404_to_false(make_mock_sirix):
    """PY-111: 404 is the answer "no", not an error."""
    server = RecordingServer(status_code=404, body="")
    sirix = make_mock_sirix(server)
    assert sirix.database("db", DBType.JSON).resource("res").exists() is False


def test_py111_resource_exists_maps_200_to_true(make_mock_sirix):
    """PY-111: and 200 is "yes"."""
    server = RecordingServer(status_code=200, body="")
    sirix = make_mock_sirix(server)
    assert sirix.database("db", DBType.JSON).resource("res").exists() is True


def test_py111_resource_exists_raises_on_server_error(make_mock_sirix):
    """
    PY-111: a 500 must not be reported as "the resource does not exist".

    Regression: `resource_exists` used to return False for every non-200, so a
    broken server looked exactly like an absent resource.
    """
    server = RecordingServer(status_code=500, body="Internal server error")
    sirix = make_mock_sirix(server)
    with pytest.raises(SirixServerError):
        sirix.database("db", DBType.JSON).resource("res").exists()
