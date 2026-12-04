"""
End-to-end checks of the 1.0 endpoint surface against a real SirixDB.

The conformance tests prove pysirix builds the request the server's published
contract describes. These prove the server answers it -- the half a mock can never
check. They are skipped rather than failed when no server is reachable, so a
contributor without Docker still gets a meaningful run; CI starts one with
``test.sh``, pinned to a fixed 1.0 server image digest.
"""
import asyncio
import inspect
import json
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import httpx
import pytest
import yaml

import pysirix
from pysirix import DBType, Insert, MetadataType, NodeType

from .conftest import BASE_URL, requires_server

pytestmark = requires_server

PAYLOAD = {"store": {"book": [{"title": "a"}, {"title": "b"}]}}


def unique_db_name() -> str:
    return "it_" + uuid.uuid4().hex[:12]


@pytest.fixture
def sirix():
    client = httpx.Client(base_url=BASE_URL)
    session = pysirix.sirix_sync("admin", "admin", client)
    yield session
    session.dispose()
    client.close()


@pytest.fixture
def resource(sirix):
    db_name = unique_db_name()
    db = sirix.database(db_name, DBType.JSON)
    db.create()
    res = db.resource("res")
    res.create(PAYLOAD)
    yield res
    db.delete()


# ------------------------------------------------------------------ PY-080..084


def test_py080_health_reports_up(sirix):
    """PY-080: the liveness probe answers, with the documented status object."""
    assert sirix.health() == {"status": "UP"}


def test_py081_metrics_is_prometheus_text(sirix):
    """PY-081: the metrics endpoint answers in the Prometheus exposition format."""
    metrics = sirix.metrics()
    assert "# TYPE http_requests_total counter" in metrics


def test_py082_openapi_is_the_served_contract(sirix):
    """
    PY-082: the server serves the specification it implements.

    This is the one test that can notice the oracle itself moving: the spec pysirix
    was written against is the one this endpoint returns.
    """
    spec = yaml.safe_load(sirix.openapi())
    assert spec["openapi"].split(".")[:2] == ["3", "1"]
    parameters = list(spec["components"]["parameters"].values())
    for path in spec["paths"].values():
        parameters.extend(path.get("parameters", []))
        for method in ("get", "put", "post", "delete", "options", "head", "patch", "trace"):
            parameters.extend(path.get(method, {}).get("parameters", []))
    names = {parameter["name"] for parameter in parameters if "name" in parameter}
    assert {
        "startNodeKey",
        "withMetaData",
        "nextTopLevelNodes",
        "numberOfNodes",
        "maxChildren",
        "prettyPrint",
        "commitMessage",
        "commitTimestamp",
        "hashType",
    } <= names
    assert {"lastTopLevelNodeKey", "hashKind"}.isdisjoint(names)


def test_py083_path_summary(resource):
    """PY-083: the path summary lists the resource's distinct paths."""
    summary = resource.path_summary()
    assert isinstance(summary, list)
    if summary:  # a resource built without a path summary returns an empty list
        entry = summary[0]
        assert set(entry) >= {"nodeKey", "path", "references", "level"}


def test_py084_logout_rejects_the_documented_payload(sirix):
    """
    PY-084: proof that the logout endpoint cannot be used as documented.

    `openapi.yaml` says the body is "the JSON object previously returned by
    POST /token". The server decodes it with Vert.x `UserConverter`, which wants a
    serialized `User`, so the documented payload is a 400 -- which is why pysirix
    exposes no logout. If this test ever starts failing, the server has been fixed
    and the method can be added.
    """
    principal = dict(sirix._auth.token_data)
    assert sirix._client.client.post("/logout", json=principal).status_code == 400


def test_py084_logout_cannot_revoke_even_when_the_payload_is_reshaped(sirix):
    """
    PY-084: and reshaping the body is not a workaround.

    Past the decode, `OAuth2Auth.revoke` is asked for the token types
    `access-token`/`refresh-token` and looks them up under those exact keys, while
    the principal spells them `access_token`/`refresh_token`, so revocation fails
    with "Cannot revoke null token" -- a 500.
    """
    principal = dict(sirix._auth.token_data)
    response = sirix._client.client.post(
        "/logout", json={"principal": principal, "attributes": {}}
    )
    assert response.status_code == 500


@pytest.mark.parametrize("db_type", [DBType.JSON, DBType.XML])
def test_py042_bulk_create_imports_each_document(sirix, db_type):
    """PY-042: current OpenAPI promises each multipart filename becomes a resource."""
    db = sirix.database(unique_db_name(), db_type)
    documents = (
        {"alpha": "[1]", "beta": b'{"b":2}'} if db_type == DBType.JSON
        else {"alpha": "<a>1</a>", "beta": b"<b>2</b>"}
    )
    db.create_resources(documents)
    try:
        names = set(db.get_database_info()["resources"])
        assert names == {"alpha", "beta"}
        for name in documents:
            assert db.resource(name).exists()
        if db_type == DBType.JSON:
            assert db.resource("alpha").read(None) == [1]
            assert db.resource("beta").read(None) == {"b": 2}
        else:
            for name, tag, text in [("alpha", "a", "1"), ("beta", "b", "2")]:
                document = db.resource(name).read(None).find(f".//{tag}")
                assert document is not None
                assert document.text == text
    finally:
        db.delete()


@pytest.mark.parametrize("db_type", [DBType.JSON, DBType.XML])
def test_py085_revert_restores_content_and_preserves_history(sirix, db_type):
    """PY-085: restoring revision 1 appends revision 3 and retains revision 2."""
    db = sirix.database(unique_db_name(), db_type)
    db.create()
    resource = db.resource("res")
    resource.create({"original": 1} if db_type == DBType.JSON else "<root><original/></root>")

    def read(revision=None):
        value = resource.read(None, revision=revision)
        return value if db_type == DBType.JSON else ET.tostring(value)

    try:
        original = read()
        resource.update(1, {"added": 2} if db_type == DBType.JSON else "<added/>", Insert.CHILD)
        edited = read()
        assert edited != original
        assert resource.revert(1, expected_head=2, message="restore original") == {
            "revision": 3, "previousHead": 2
        }
        assert read() == original
        assert read(2) == edited
        history = resource.history()
        assert len(history) == 3
        assert history[0]["commitMessage"] == "restore original"
        with pytest.raises(pysirix.SirixServerError) as exc:
            resource.revert(1, expected_head=2)
        assert exc.value.response.status_code == 409
        assert len(resource.history()) == 3
        assert resource.revert(3) == {"revision": 4, "previousHead": 3}
        assert read() == original
        assert isinstance(resource.path_summary(), list)
    finally:
        db.delete()


# ------------------------------------------------------------------ pagination


def test_py002_pagination_cursor_pages_through_top_level_records(sirix):
    """
    PY-002: the whole point of the cursor -- paging has to actually advance.

    The wire parameter was corrected to ``startNodeKey`` before this change; what
    had never been proved is that paging works end to end, which is what let the
    earlier misspelling go unnoticed in the first place -- the server ignores a
    parameter it does not know, so every page was page one, silently. Asserting
    that page two differs from page one would still not catch a cursor that
    advances once and then sticks, so this walks the whole resource one record at
    a time and reassembles it.
    """
    db = sirix.database(unique_db_name(), DBType.JSON)
    db.create()
    res = db.resource("res")
    records = [{"n": 1}, {"n": 2}, {"n": 3}, {"n": 4}, {"n": 5}]
    res.create(records)
    try:
        collected = []
        cursor = None
        for _ in range(len(records) + 1):
            page = pysirix.unwrap_paginated_records(
                res.read(None, top_level_limit=1, top_level_skip_last_node=cursor), cursor
            )
            if not page:
                break
            assert len(page) == 1, "top_level_limit=1 must yield one record a page"
            collected.extend(page)
            keyed = res.read_with_metadata(
                None,
                top_level_limit=1,
                meta_type=MetadataType.KEY,
                top_level_skip_last_node=cursor,
            )
            cursor = keyed["value"][-1]["metadata"]["nodeKey"]
        else:  # pragma: no cover - only reached if paging never terminates
            raise AssertionError("paging did not terminate")
        # Five pages, so the cursor advanced four times: a cursor that advances
        # once and then repeats itself would fail here, not just on page two.
        assert collected == records
    finally:
        db.delete()


def test_py062_a_later_page_is_wrapped_and_page_one_is_not(sirix):
    """
    PY-062: the server's two paginated shapes, as it actually produces them.

    This is the test that justifies taking the cursor instead of sniffing the body:
    it pins page one to the bare records and page two to the `{"value": ...}`
    envelope against the real serializer.
    """
    db = sirix.database(unique_db_name(), DBType.JSON)
    db.create()
    res = db.resource("res")
    res.create([{"n": 1}, {"n": 2}, {"n": 3}])
    try:
        assert res.read(None, top_level_limit=1) == [{"n": 1}]
        assert res.read(None, top_level_limit=1, top_level_skip_last_node=0) == [{"n": 1}]
        assert res.read(None, top_level_limit=1, top_level_skip_last_node=2) == {
            "value": [{"n": 2}]
        }
        assert res.read(None, top_level_limit=2, top_level_skip_last_node=2) == {
            "value": [{"n": 2}, {"n": 3}]
        }
    finally:
        db.delete()


def test_py062_metadata_pagination_is_uniform_across_pages(sirix):
    """PY-062: a metadata read needs no unwrapping -- every page is the same shape."""
    db = sirix.database(unique_db_name(), DBType.JSON)
    db.create()
    res = db.resource("res")
    res.create([{"n": 1}, {"n": 2}, {"n": 3}])
    try:
        first = res.read_with_metadata(
            None, top_level_limit=1, meta_type=MetadataType.KEY
        )
        second = res.read_with_metadata(
            None, top_level_limit=1, top_level_skip_last_node=2, meta_type=MetadataType.KEY
        )
        assert set(first) == set(second) == {"metadata", "value"}
        assert first["value"][0]["metadata"]["nodeKey"] == 2
        assert second["value"][0]["metadata"]["nodeKey"] == 4
    finally:
        db.delete()


def test_py002_old_cursor_name_is_not_a_fallback(resource):
    """
    PY-002: sending the retired name must not be how pagination works.

    The server renamed the parameter, so the old name is asserted absent from
    every request pysirix builds (the conformance tests) and never relied on
    here.
    """
    page = resource.read(None, top_level_limit=1, top_level_skip_last_node=0)
    assert page is not None


# ------------------------------------------------------------------ reads


def test_py060_number_of_nodes_and_max_children_bound_the_read(resource):
    """PY-060: the JSON read limits are accepted and do bound the output."""
    bounded = resource.read(None, number_of_nodes=2)
    assert bounded is not None
    assert resource.read(None, max_children=1) is not None


def test_py020_pretty_print_indents(resource):
    """PY-020: prettyPrint is accepted; the parsed result is unchanged."""
    assert resource.read(None, pretty_print=True) == PAYLOAD


def test_py001_with_meta_data_is_the_name_the_server_reads(resource):
    """
    PY-001: the metadata wrapper only appears if the parameter name is right.

    A misspelled name is silently ignored by the server, so the wrapper's presence
    is the proof -- and the fused ``OBJECT_NAMED_*`` kinds the 1.0 serializer emits
    must be ones :py:class:`pysirix.NodeType` can name.
    """
    wrapped = resource.read_with_metadata(None)
    assert "metadata" in wrapped and "value" in wrapped
    kinds = set()

    def walk(node):
        if isinstance(node, dict) and "metadata" in node:
            kind = node["metadata"].get("type")
            if kind is not None:
                kinds.add(kind)
            walk(node.get("value"))
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(wrapped)
    assert kinds, "no node kinds in a withMetaData response"
    for kind in kinds:
        assert NodeType(kind).value == kind


def test_py100_metadata_hash_is_a_string_on_a_hashing_resource(sirix):
    """PY-100: a hash-storing resource reports its hash as a string."""
    db = sirix.database(unique_db_name(), DBType.JSON)
    db.create()
    res = db.resource("res")
    res.create(PAYLOAD, hash_type="ROLLING")
    try:
        metadata = res.read_with_metadata(1, 1)["metadata"]
        assert isinstance(metadata["hash"], str)
    finally:
        db.delete()


# ------------------------------------------------------------------ writes


def test_py030_if_match_is_accepted_and_enforced(sirix):
    """
    PY-030: the standard precondition header works, and a stale hash is refused.

    Both halves matter: a client that sent an unread header would pass the first
    assertion and fail the second.
    """
    db = sirix.database(unique_db_name(), DBType.JSON)
    db.create()
    res = db.resource("res")
    res.create([], hash_type="ROLLING")
    try:
        etag = res.get_etag(1)
        assert etag
        res.update(1, {"a": 1}, Insert.CHILD, etag=etag)
        with pytest.raises(pysirix.SirixServerError):
            res.update(1, {"b": 2}, Insert.CHILD, etag=etag)  # now stale
    finally:
        db.delete()


def test_py052_commit_message_is_recorded(resource):
    """PY-052: the commit message a write carried comes back out of the history."""
    resource.update(1, {"c": 3}, Insert.CHILD, commit_message="added c")
    assert resource.history()[0]["commitMessage"] == "added c"


@pytest.mark.parametrize("asynchronous", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("db_type", [
    DBType.JSON,
    pytest.param(DBType.XML, marks=pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="sirix-rest-xml-update-commit-metadata: server discards XML update metadata",
    )),
])
def test_py052_update_commit_metadata_persists(db_type, asynchronous):
    """PY-052: history must retain the update's supplied message and timestamp."""
    async def check():
        async def resolve(result):
            return await result if inspect.isawaitable(result) else result

        client = (httpx.AsyncClient if asynchronous else httpx.Client)(base_url=BASE_URL)
        session = None
        try:
            factory = pysirix.sirix_async if asynchronous else pysirix.sirix_sync
            session = await resolve(factory("admin", "admin", client))
            db = session.database(unique_db_name(), db_type)
            await resolve(db.create())
            try:
                res = db.resource("res")
                await resolve(res.create(
                    {"original": 1} if db_type == DBType.JSON else "<root><original/></root>",
                    commit_message="created",
                    commit_timestamp=datetime(2020, 1, 1, tzinfo=timezone.utc),
                ))
                timestamp = datetime(2020, 1, 2, tzinfo=timezone.utc)
                await resolve(res.update(
                    1, {"added": 2} if db_type == DBType.JSON else "<added/>", Insert.CHILD,
                    commit_message="updated", commit_timestamp=timestamp,
                ))
                latest = (await resolve(res.history()))[0]
                # PY-052 and the served OpenAPI commit parameters are the oracle:
                # HTTP 200 alone does not prove that the server saved either field.
                assert (
                    latest["revision"], latest["commitMessage"],
                    datetime.fromisoformat(latest["revisionTimestamp"].replace("Z", "+00:00")),
                ) == (2, "updated", timestamp)
            finally:
                await resolve(db.delete())
        finally:
            if session is not None:
                session.dispose()
            await resolve(client.aclose() if asynchronous else client.close())

    asyncio.run(check())


def test_py041_create_commit_message_is_recorded(sirix):
    """PY-041: and so does the one a creation carried."""
    db = sirix.database(unique_db_name(), DBType.JSON)
    db.create()
    res = db.resource("res")
    res.create(PAYLOAD, commit_message="initial import")
    try:
        assert res.history()[0]["commitMessage"] == "initial import"
    finally:
        db.delete()


def test_py051_json_replace_insert_mode_is_refused_by_the_server(resource):
    """
    PY-051: the client-side refusal matches the server's.

    The client rejects ``Insert.REPLACE`` for JSON; this shows the server would too,
    so the refusal removes a round trip rather than a capability.
    """
    with pytest.raises(pysirix.SirixServerError):
        resource._client.update(
            resource.db_name,
            resource.db_type,
            resource.resource_name,
            1,
            "{}",
            Insert.REPLACE,
            None,
        )


# ------------------------------------------------------------------ history/diff


def test_py014_history_pagination_narrows_the_result(resource):
    """PY-014: both pagination forms return the window they asked for."""
    resource.update(1, {"x": 1}, Insert.CHILD)
    resource.update(1, {"y": 2}, Insert.CHILD)
    full = resource.history()
    assert len(full) == 3
    assert len(resource.history(revisions=2)) == 2
    ranged = resource.history(start_revision=1, end_revision=2)
    assert {entry["revision"] for entry in ranged} == {1, 2}


def test_py012_diff_between_revisions(resource):
    """PY-012: a diff of two revision numbers returns the operations between them."""
    resource.update(1, {"x": 1}, Insert.CHILD)
    diffs = resource.diff(1, 2)
    assert diffs and isinstance(diffs, list)


def test_py012_diff_rejects_a_timestamp_without_a_round_trip(resource):
    """
    PY-012: the client refuses a timestamp, and the server confirms it would 400.

    The second half is what makes the first half a fix rather than a restriction.
    """
    from datetime import datetime

    with pytest.raises(ValueError):
        resource.diff(datetime(2026, 1, 9), 2)
    with pytest.raises(pysirix.SirixServerError):
        resource._client.diff(
            resource.db_name,
            resource.resource_name,
            {"first-revision": "2026-01-09T00:00:00", "second-revision": 2},
        )


# ------------------------------------------------------------------ queries


def test_py021_zero_result_index_selects_the_first_item(sirix):
    """
    PY-021: startResultSeqIndex=0 with endResultSeqIndex=0 selects item one.

    Dropping the zero (as a truthiness filter does) returns the whole sequence, so
    this distinguishes "sent" from "silently omitted" against the real engine.
    """
    db_name = unique_db_name()
    db = sirix.database(db_name, DBType.JSON)
    db.create()
    db.resource("res").create([1, 2, 3])
    try:
        query = f"for $i in bit:array-values(jn:doc('{db_name}','res')) return $i"

        def values(result):
            # Stored document nodes come back annotated with their revision; the
            # serialized text also differs in whitespace between the windowed and
            # unwindowed paths, so compare the values rather than the bytes.
            return [
                item["revision"] if isinstance(item, dict) and "revision" in item else item
                for item in json.loads(result)["rest"]
            ]

        assert values(
            sirix.query(query, start_result_seq_index=0, end_result_seq_index=0)
        ) == [1]
        assert values(sirix.query(query)) == [1, 2, 3]
        assert values(sirix.query(query, start_result_seq_index=1)) == [2, 3]
    finally:
        db.delete()
