"""
Conformance: query parameter names, revision selection, presence-valued parameters
and the optimistic-concurrency header.

Every test names the requirement from ``CONFORMANCE.md`` it covers. The
assertions are on the request pysirix actually built, so they fail if the wire
format drifts from the server's contract even when the Python API is unchanged.
"""
from datetime import datetime

import pytest

import pysirix
from pysirix import DBType, Insert, MetadataType
from pysirix.resource import Resource

from .conftest import RecordingServer, run_async


def params_of(request):
    return request.url.params


# ------------------------------------------------------------------ PY-001..004


def test_py001_metadata_parameter_is_with_meta_data(mock_sirix):
    """PY-001: the parameter is named withMetaData, the name JsonGet.kt reads."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").read_with_metadata(None)
    sent = params_of(server.only("GET", "/db/res"))
    assert sent.get_list("withMetaData") == ["true"]
    assert "withMetadata" not in sent


@pytest.mark.parametrize(
    "meta_type,expected",
    [
        (MetadataType.ALL, "true"),
        (MetadataType.KEY, "nodeKey"),
        (MetadataType.KEYAndCHILD, "nodeKeyAndChildCount"),
    ],
)
def test_py001_metadata_values_are_the_servers_enum(mock_sirix, meta_type, expected):
    """PY-001: the three values the server's withMetaData enum accepts."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").read_with_metadata(
        None, meta_type=meta_type
    )
    assert params_of(server.only("GET", "/db/res")).get_list("withMetaData") == [
        expected
    ]


def test_py002_pagination_cursor_is_start_node_key():
    """PY-002: the cursor goes out as startNodeKey, never lastTopLevelNodeKey."""
    params = Resource._build_read_params(
        None, None, None, top_level_limit=10, start_node_key=5
    )
    assert params["startNodeKey"] == 5
    assert params["nextTopLevelNodes"] == 10
    assert "lastTopLevelNodeKey" not in params


def test_py002_pagination_cursor_omitted_when_unset():
    """PY-002: no cursor means no cursor parameter -- page one starts at the root."""
    params = Resource._build_read_params(None, None, None, top_level_limit=10)
    assert "startNodeKey" not in params
    assert "lastTopLevelNodeKey" not in params


def test_py002_deprecated_cursor_alias_still_maps_to_start_node_key():
    """PY-002: the old pysirix parameter name keeps working, on the new wire name."""
    params = Resource._build_read_params(
        None, None, None, top_level_limit=10, top_level_skip_last_node=7
    )
    assert params["startNodeKey"] == 7


def test_py002_cursor_alias_conflict_is_rejected():
    """PY-002: one wire parameter, so two names must not disagree silently."""
    with pytest.raises(ValueError, match="same pagination"):
        Resource._build_read_params(
            None, None, None, start_node_key=5, top_level_skip_last_node=7
        )


def test_py002_pagination_cursor_reaches_the_wire(mock_sirix):
    """PY-002: end to end, through the public read() API."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").read(
        None, top_level_limit=2, start_node_key=11
    )
    sent = params_of(server.only("GET", "/db/res"))
    assert sent.get_list("startNodeKey") == ["11"]
    assert sent.get_list("nextTopLevelNodes") == ["2"]
    assert "lastTopLevelNodeKey" not in sent


def test_py003_no_hash_kind_parameter_is_ever_sent(mock_sirix):
    """PY-003: hashKind is not a REST parameter; it must not appear."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create([], hash_type="ROLLING")
    sent = params_of(server.only("PUT", "/db/res"))
    assert "hashKind" not in sent
    assert sent.get_list("hashType") == ["ROLLING"]


def test_py003_resource_create_has_no_hash_kind_argument():
    """PY-003: the dead parameter is gone from the API, not merely unused."""
    import inspect

    assert "hash_kind" not in inspect.signature(Resource.create).parameters


def test_py004_dewey_ids_only_sent_when_requested(mock_sirix):
    """PY-004: useDeweyIDs=true only when asked for."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    resource.create([])
    assert "useDeweyIDs" not in params_of(server.sent("PUT")[0]).keys()
    resource.create([], use_dewey_ids=True)
    assert params_of(server.sent("PUT")[1]).get_list("useDeweyIDs") == ["true"]


# ------------------------------------------------------------------ PY-010..014


def test_py010_int_revision_is_revision():
    """PY-010: a revision number goes out as `revision`."""
    assert Resource._build_read_params(None, 3) == {"revision": 3}


def test_py010_datetime_revision_is_revision_timestamp():
    """PY-010: a timestamp goes out as `revision-timestamp`, in ISO-8601."""
    when = datetime(2026, 1, 9, 15, 30)
    assert Resource._build_read_params(None, when) == {
        "revision-timestamp": "2026-01-09T15:30:00"
    }


def test_py011_int_revision_range():
    """PY-011: a numeric range goes out as start-revision/end-revision."""
    assert Resource._build_read_params(None, (2, 5)) == {
        "start-revision": 2,
        "end-revision": 5,
    }


def test_py011_datetime_revision_range():
    """PY-011: a timestamp range uses the -timestamp parameter names."""
    first = datetime(2026, 1, 9, 15, 30)
    second = datetime(2026, 1, 10, 8, 0)
    assert Resource._build_read_params(None, (first, second)) == {
        "start-revision-timestamp": "2026-01-09T15:30:00",
        "end-revision-timestamp": "2026-01-10T08:00:00",
    }


def test_py012_diff_sends_integer_revisions(mock_sirix):
    """PY-012: first-/second-revision are integers on the wire."""
    server, sirix = mock_sirix
    server.json_body = {"diffs": []}
    sirix.database("db", DBType.JSON).resource("res").diff(1, 2)
    sent = params_of(server.only("GET", "/db/res/diff"))
    assert sent.get_list("first-revision") == ["1"]
    assert sent.get_list("second-revision") == ["2"]


def test_py012_diff_rejects_timestamp_revisions(mock_sirix):
    """PY-012: a timestamp would be a guaranteed 400; refuse before the request."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    with pytest.raises(ValueError, match="revision numbers only"):
        resource.diff(datetime(2026, 1, 9), 2)
    with pytest.raises(ValueError, match="revision numbers only"):
        resource.diff(1, datetime(2026, 1, 9))
    assert server.sent("GET", "/db/res/diff") == []


def test_py013_diff_rejects_non_increasing_revisions(mock_sirix):
    """PY-013: the server requires 1 <= first < second."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    with pytest.raises(ValueError, match="less than"):
        resource.diff(2, 2)
    with pytest.raises(ValueError, match="less than"):
        resource.diff(3, 2)
    with pytest.raises(ValueError, match="at least 1"):
        resource.diff(0, 2)


def test_py012_diff_forwards_start_node_key_and_max_depth(mock_sirix):
    """PY-012: the diff subtree filter is startNodeKey, as on the read path."""
    server, sirix = mock_sirix
    server.json_body = {"diffs": []}
    sirix.database("db", DBType.JSON).resource("res").diff(
        1, 2, node_id=4, max_depth=3, include_data=False
    )
    sent = params_of(server.only("GET", "/db/res/diff"))
    assert sent.get_list("startNodeKey") == ["4"]
    assert sent.get_list("maxDepth") == ["3"]
    assert sent.get_list("include-data") == ["false"]


def test_py014_history_pagination_forms(mock_sirix):
    """PY-014: revisions=N and the explicit range both reach the wire."""
    server, sirix = mock_sirix
    server.json_body = {"history": []}
    resource = sirix.database("db", DBType.JSON).resource("res")
    resource.history(revisions=5)
    assert params_of(server.sent("GET", "/db/res/history")[0]).get_list(
        "revisions"
    ) == ["5"]
    resource.history(start_revision=2, end_revision=4)
    sent = params_of(server.sent("GET", "/db/res/history")[1])
    assert sent.get_list("startRevision") == ["2"]
    assert sent.get_list("endRevision") == ["4"]


def test_py014_history_rejects_half_a_range(mock_sirix):
    """PY-014: the server needs both halves; half a range is a client error."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    with pytest.raises(ValueError, match="given together"):
        resource.history(start_revision=2)
    with pytest.raises(ValueError, match="given together"):
        resource.history(end_revision=2)


def test_py014_history_rejects_mixed_pagination_forms(mock_sirix):
    """PY-014: the two forms are mutually exclusive server-side."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    with pytest.raises(ValueError, match="mutually exclusive"):
        resource.history(revisions=3, start_revision=1, end_revision=2)


def test_py014_history_unpaginated_sends_no_parameters(mock_sirix):
    """PY-014: the default is the full history, with no pagination parameters."""
    server, sirix = mock_sirix
    server.json_body = {"history": []}
    sirix.database("db", DBType.JSON).resource("res").history()
    assert str(server.only("GET", "/db/res/history").url.query, "utf-8") == ""


# ------------------------------------------------------------------ PY-020..021


def test_py020_pretty_print_is_presence_valued(mock_sirix):
    """PY-020: prettyPrint=false would ENABLE it, so false means omit it."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    resource.read(None, pretty_print=False)
    assert "prettyPrint" not in params_of(server.sent("GET")[0])
    resource.read(None, pretty_print=True)
    assert params_of(server.sent("GET")[1]).get_list("prettyPrint") == ["true"]


def test_py021_zero_result_index_is_sent(mock_sirix):
    """PY-021: startResultSeqIndex=0 is a real window, not an absent parameter."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").query(
        "1", start_result_seq_index=0, end_result_seq_index=0
    )
    sent = params_of(server.only("GET", "/db/res"))
    assert sent.get_list("startResultSeqIndex") == ["0"]
    assert sent.get_list("endResultSeqIndex") == ["0"]


def test_py021_zero_result_index_is_sent_in_global_query_body(mock_sirix):
    """PY-021: the same for the POST / query body, where 0 is a JSON 0."""
    import json

    server, sirix = mock_sirix
    sirix.query("1", start_result_seq_index=0, end_result_seq_index=0)
    body = json.loads(server.only("POST", "/").content)
    assert body["startResultSeqIndex"] == 0
    assert body["endResultSeqIndex"] == 0


def test_py021_zero_node_id_is_sent():
    """PY-021: node key 0 is the document root, not "no node"."""
    assert Resource._build_read_params(0) == {"nodeId": 0}


def test_py021_zero_max_level_is_sent():
    """PY-021: maxLevel=0 asks for the start node alone."""
    assert Resource._build_read_params(None, None, 0) == {"maxLevel": 0}


# ------------------------------------------------------------------ PY-030..032


def test_py030_update_sends_if_match(mock_sirix):
    """PY-030: the precondition goes in the standard If-Match header."""
    server, sirix = mock_sirix
    server.headers = {"ETag": "123"}
    sirix.database("db", DBType.JSON).resource("res").update(1, {}, etag="123")
    request = server.only("POST", "/db/res")
    assert request.headers["If-Match"] == "123"


def test_py030_delete_sends_if_match(mock_sirix):
    """PY-030: deletes carry the same precondition as updates."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").delete(1, "123")
    assert server.only("DELETE", "/db/res").headers["If-Match"] == "123"


def test_py030_fetched_hash_is_sent_as_if_match(mock_sirix):
    """PY-030: a hash fetched by HEAD is forwarded as If-Match, not as ETag."""
    server, sirix = mock_sirix
    server.headers = {"ETag": "456"}
    sirix.database("db", DBType.JSON).resource("res").update(1, {})
    request = server.only("POST", "/db/res")
    assert request.headers["If-Match"] == "456"
    assert "etag" not in request.headers


@pytest.mark.parametrize("headers", [{}, {"ETag": ""}])
def test_py031_no_hash_means_no_precondition(make_mock_sirix, headers):
    """PY-031: a hashType=NONE resource must be written without a precondition."""
    server = RecordingServer(headers=headers)
    sirix = make_mock_sirix(server)
    resource = sirix.database("db", DBType.JSON).resource("res")
    assert resource.get_etag(1) is None
    resource.update(1, {})
    resource.delete(1, None)
    for request in server.sent("POST", "/db/res") + server.sent("DELETE", "/db/res"):
        assert "if-match" not in request.headers
        assert "etag" not in request.headers


def test_py032_quoted_hash_is_forwarded_verbatim(make_mock_sirix):
    """PY-032: RFC-7232 quotes are the server's to strip, not the client's."""
    server = RecordingServer(headers={"ETag": '"789"'})
    sirix = make_mock_sirix(server)
    resource = sirix.database("db", DBType.JSON).resource("res")
    assert resource.get_etag(1) == '"789"'
    resource.update(1, {})
    assert server.only("POST", "/db/res").headers["If-Match"] == '"789"'


@pytest.mark.parametrize("headers", [{}, {"ETag": ""}])
def test_py031_async_no_hash_means_no_precondition(headers):
    """PY-031: the asynchronous path behaves identically."""
    server = RecordingServer(headers=headers)

    async def action(sirix):
        resource = sirix.database("db", DBType.JSON).resource("res")
        assert await resource.get_etag(1) is None
        await resource.update(1, {})
        await resource.delete(1, None)

    run_async(server, action)
    for request in server.sent("POST", "/db/res") + server.sent("DELETE", "/db/res"):
        assert "if-match" not in request.headers
        assert "etag" not in request.headers


def test_py030_async_update_sends_if_match():
    """PY-030: the asynchronous path sends If-Match too."""
    server = RecordingServer(headers={"ETag": "123"})

    async def action(sirix):
        await sirix.database("db", DBType.JSON).resource("res").update(1, {})

    run_async(server, action)
    assert server.only("POST", "/db/res").headers["If-Match"] == "123"


# ------------------------------------------------------------------ PY-040..042


def test_py040_hash_type_defaults_to_none(mock_sirix):
    """PY-040: the client default matches the server default."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create([])
    assert params_of(server.only("PUT", "/db/res")).get_list("hashType") == ["NONE"]


def test_py041_commit_message_and_timestamp_on_create(mock_sirix):
    """PY-041: both commit parameters are forwarded on creation."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create(
        [],
        commit_message="initial",
        commit_timestamp=datetime(2026, 1, 9, 15, 30),
    )
    sent = params_of(server.only("PUT", "/db/res"))
    assert sent.get_list("commitMessage") == ["initial"]
    assert sent.get_list("commitTimestamp") == ["2026-01-09T15:30:00"]


def test_py041_string_commit_timestamp_is_passed_through(mock_sirix):
    """PY-041: an ISO-8601 string the caller already has is not reformatted."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create(
        [], commit_timestamp="2026-01-09T15:30:00Z"
    )
    assert params_of(server.only("PUT", "/db/res")).get_list("commitTimestamp") == [
        "2026-01-09T15:30:00Z"
    ]


def test_py041_commit_parameters_omitted_when_unset(mock_sirix):
    """PY-041: no commit metadata means no commit parameters."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create([])
    sent = params_of(server.only("PUT", "/db/res"))
    assert "commitMessage" not in sent
    assert "commitTimestamp" not in sent


def test_py042_bulk_create_is_not_exposed():
    """
    PY-042: the server's multipart bulk create answers 201 and creates nothing.

    `CreateMultipleResources` delegates to `AbstractCreateHandler.handle`, which
    returns early when the request has no `:resource` path parameter -- which a
    `POST /{database}` never has -- so the upload branch never runs. A client method
    that silently discards every uploaded resource is worse than no method, so there
    is none to find.
    """
    from pysirix import Database
    from pysirix.async_client import AsyncClient
    from pysirix.sync_client import SyncClient

    assert not hasattr(Database, "create_resources")
    assert not hasattr(SyncClient, "create_resources")
    assert not hasattr(AsyncClient, "create_resources")


# ------------------------------------------------------------------ PY-050..052


@pytest.mark.parametrize(
    "insert,expected",
    [
        (Insert.CHILD, "asFirstChild"),
        (Insert.LEFT, "asLeftSibling"),
        (Insert.RIGHT, "asRightSibling"),
    ],
)
def test_py050_json_update_always_sends_insert(mock_sirix, insert, expected):
    """PY-050: the server requires `insert`, and these are its JSON modes."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").update(1, {}, insert)
    assert params_of(server.only("POST", "/db/res")).get_list("insert") == [expected]


def test_py051_json_update_rejects_replace(mock_sirix):
    """PY-051: JsonInsertionMode has no REPLACE; refuse before the 400."""
    server, sirix = mock_sirix
    resource = sirix.database("db", DBType.JSON).resource("res")
    with pytest.raises(ValueError, match="not a JSON insertion mode"):
        resource.update(1, {}, Insert.REPLACE)
    assert server.sent("POST", "/db/res") == []


def test_py051_xml_update_still_allows_replace(mock_sirix):
    """PY-051: `replace` is an XML insertion mode, and must stay available."""
    server, sirix = mock_sirix
    server.body = "<a/>"
    sirix.database("db", DBType.XML).resource("res").update(1, "<a/>", Insert.REPLACE)
    assert params_of(server.only("POST", "/db/res")).get_list("insert") == ["replace"]


def test_py052_commit_message_and_timestamp_on_update(mock_sirix):
    """PY-052: both commit parameters are forwarded on an update."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").update(
        1, {}, commit_message="tweak", commit_timestamp="2026-01-09T15:30:00Z"
    )
    sent = params_of(server.only("POST", "/db/res"))
    assert sent.get_list("commitMessage") == ["tweak"]
    assert sent.get_list("commitTimestamp") == ["2026-01-09T15:30:00Z"]


# ------------------------------------------------------------------ PY-060..061


def test_py060_read_parameter_names():
    """PY-060: every read limit goes out under the server's own name."""
    assert Resource._build_read_params(
        1,
        None,
        2,
        top_level_limit=3,
        start_node_key=4,
        number_of_nodes=5,
        max_children=6,
    ) == {
        "nodeId": 1,
        "maxLevel": 2,
        "nextTopLevelNodes": 3,
        "startNodeKey": 4,
        "numberOfNodes": 5,
        "maxChildren": 6,
    }


def test_py060_unset_read_parameters_are_absent():
    """PY-060: a read with no limits sends no limit parameters."""
    assert Resource._build_read_params(None) == {}


@pytest.mark.parametrize(
    "db_type,expected",
    [(DBType.JSON, "application/json"), (DBType.XML, "application/xml")],
)
def test_py061_reads_send_matching_accept(make_mock_sirix, db_type, expected):
    """PY-061: Accept selects the server's JSON or XML pipeline."""
    server = RecordingServer(body="<a/>" if db_type is DBType.XML else "{}")
    sirix = make_mock_sirix(server)
    resource = sirix.database("db", db_type).resource("res")
    resource.read(None)
    assert server.only("GET", "/db/res").headers["Accept"] == expected


@pytest.mark.parametrize(
    "db_type,expected",
    [(DBType.JSON, "application/json"), (DBType.XML, "application/xml")],
)
def test_py061_head_requests_send_matching_accept(make_mock_sirix, db_type, expected):
    """PY-061: both head routes are registered with `produces`, so Accept is required."""
    server = RecordingServer(headers={"ETag": "1"})
    sirix = make_mock_sirix(server)
    resource = sirix.database("db", db_type).resource("res")
    resource.exists()
    resource.get_etag(1)
    for request in server.sent("HEAD", "/db/res"):
        assert request.headers["Accept"] == expected


# ------------------------------------------------------------------ PY-062


def test_py062_read_returns_the_body_unchanged(mock_sirix):
    """PY-062: no reshaping -- a read hands back what the server sent."""
    server, sirix = mock_sirix
    server.json_body = {"value": [{"n": 2}]}
    assert sirix.database("db", DBType.JSON).resource("res").read(
        None, top_level_limit=1, start_node_key=2
    ) == {"value": [{"n": 2}]}


def test_py062_unwrap_uses_the_cursor_not_the_shape():
    """
    PY-062: the cursor decides, because the shape cannot.

    A root object with a member named `value` makes page one look exactly like a
    later page's envelope, so a shape-sniffing unwrapper would strip a real document
    member. Page one is therefore never unwrapped.
    """
    from pysirix import unwrap_paginated_records

    page_one_that_looks_wrapped = {"value": [1, 2]}
    assert unwrap_paginated_records(page_one_that_looks_wrapped, None) == {
        "value": [1, 2]
    }
    assert unwrap_paginated_records(page_one_that_looks_wrapped, 0) == {
        "value": [1, 2]
    }
    assert unwrap_paginated_records({"value": [{"n": 2}]}, 2) == [{"n": 2}]


def test_py062_unwrap_leaves_a_bare_page_alone():
    """PY-062: a page that is already a list of records passes straight through."""
    from pysirix import unwrap_paginated_records

    assert unwrap_paginated_records([{"n": 1}], None) == [{"n": 1}]
    assert unwrap_paginated_records([{"n": 2}], 2) == [{"n": 2}]


def test_py062_unwrap_leaves_an_unexpected_envelope_alone():
    """PY-062: anything that is not exactly the envelope is not touched."""
    from pysirix import unwrap_paginated_records

    body = {"value": [1], "other": 2}
    assert unwrap_paginated_records(body, 2) == body


# ------------------------------------------------------------------ PY-070..072


def test_py070_global_query_posts_a_json_body(mock_sirix):
    """PY-070: a server-wide query is a POST to / with a `query` field."""
    import json

    server, sirix = mock_sirix
    sirix.query(
        "1",
        start_result_seq_index=1,
        end_result_seq_index=2,
        commit_message="m",
        commit_timestamp="2026-01-09T15:30:00Z",
    )
    body = json.loads(server.only("POST", "/").content)
    assert body == {
        "query": "1",
        "startResultSeqIndex": 1,
        "endResultSeqIndex": 2,
        "commitMessage": "m",
        "commitTimestamp": "2026-01-09T15:30:00Z",
    }


def test_py071_plan_is_a_json_boolean(mock_sirix):
    """PY-071: `plan` is a boolean field, and planStage one of the server's stages."""
    import json

    server, sirix = mock_sirix
    sirix.query("1", plan=True, plan_stage="candidates")
    body = json.loads(server.only("POST", "/").content)
    assert body["plan"] is True
    assert body["planStage"] == "candidates"


def test_py071_plan_false_is_still_sent(mock_sirix):
    """PY-071: an explicit plan=False is a request, not an omission."""
    import json

    server, sirix = mock_sirix
    sirix.query("1", plan=False)
    assert json.loads(server.only("POST", "/").content)["plan"] is False


def test_py071_unknown_plan_stage_is_rejected(mock_sirix):
    """PY-071: the server's planStage enum is closed."""
    server, sirix = mock_sirix
    with pytest.raises(ValueError, match="plan_stage must be one of"):
        sirix.query("1", plan_stage="guessed")
    assert server.sent("POST", "/") == []


def test_py072_resource_query_is_a_get(mock_sirix):
    """PY-072: a resource-scoped query is a read, so it needs only the view role."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").query("1")
    assert params_of(server.only("GET", "/db/res")).get_list("query") == ["1"]
