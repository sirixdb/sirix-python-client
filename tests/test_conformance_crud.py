"""
Conformance: endpoint request shapes (CONFORMANCE.md section 14).

Method, path and headers, for the endpoints whose parameters were already pinned
but whose shape was not. Mutation testing is what put this file here: renaming
`Content-Type` to nonsense, or sending `DELETE` to the wrong path, left the suite
green, because every assertion was about query parameters.
"""
import json

import httpx
import pytest

import pysirix
from pysirix import DBType, SirixServerError

from .conftest import RecordingServer


JSON_MEDIA = "application/json"
XML_MEDIA = "application/xml"


# ------------------------------------------------------------------ PY-130


def test_py130_database_create_is_a_put_with_the_type_as_content_type(mock_sirix):
    """PY-130: the database type travels in Content-Type, not in a parameter."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).create()
    request = server.only("PUT", "/db")
    assert request.headers["content-type"] == JSON_MEDIA


def test_py130_xml_database_create_sends_the_xml_media_type(mock_sirix):
    """PY-130: and the XML type for an XML database."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.XML).create()
    assert server.only("PUT", "/db").headers["content-type"] == XML_MEDIA


# ------------------------------------------------------------------ PY-131


def test_py131_database_info_is_a_get_asking_for_json(mock_sirix):
    """
    PY-131: database info is JSON whatever the database stores.

    Regression: the asynchronous client sent no Accept at all here, so the server
    chose for it.
    """
    server, sirix = mock_sirix
    sirix.database("db", DBType.XML).get_database_info()
    request = server.only("GET", "/db")
    assert request.headers["accept"] == JSON_MEDIA


def test_py131_async_database_info_is_a_get_asking_for_json(server):
    """PY-131: the asynchronous client sends the same Accept."""
    from .conftest import run_async

    async def action(sirix):
        return await sirix.database("db", DBType.XML).get_database_info()

    run_async(server, action)
    assert server.only("GET", "/db").headers["accept"] == JSON_MEDIA


def test_py131_database_delete_is_a_delete_on_the_database(mock_sirix):
    """PY-131: deleting one database must not be a request to the server root."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).delete()
    assert server.only("DELETE", "/db") is not None
    assert server.sent("DELETE", "/") == []


def test_py131_delete_all_is_a_delete_on_the_root(mock_sirix):
    """PY-131: and deleting everything is the root, not a database named "/"."""
    server, sirix = mock_sirix
    sirix.delete_all()
    assert server.only("DELETE", "/").url.path == "/"


# ------------------------------------------------------------------ PY-132


def test_py132_server_info_asks_for_resources_by_default(make_mock_sirix):
    """PY-132: the default is the informative answer, resources included."""
    server = RecordingServer(json_body={"databases": []})
    sirix = make_mock_sirix(server)
    sirix.get_info()
    request = server.only("GET", "/")
    assert request.url.params.get_list("withResources") == ["true"]


def test_py132_server_info_without_resources_sends_no_parameter(make_mock_sirix):
    """PY-132: asking for less sends nothing rather than `withResources=false`."""
    server = RecordingServer(json_body={"databases": []})
    sirix = make_mock_sirix(server)
    sirix.get_info(resources=False)
    assert "withResources" not in server.only("GET", "/").url.params


# ------------------------------------------------------------------ PY-133


@pytest.mark.parametrize(
    "db_type,expected", [(DBType.JSON, JSON_MEDIA), (DBType.XML, XML_MEDIA)]
)
def test_py133_resource_exists_is_a_head_with_a_matching_accept(
    make_mock_sirix, db_type, expected
):
    """PY-133: existence is a HEAD on the resource, typed like a read."""
    server = RecordingServer()
    sirix = make_mock_sirix(server)
    sirix.database("db", db_type).resource("res").exists()
    request = server.only("HEAD", "/db/res")
    assert request.headers["accept"] == expected


@pytest.mark.parametrize("status,expected", [(200, True), (404, False)])
def test_py133_exists_maps_the_two_documented_statuses(
    make_mock_sirix, status, expected
):
    """PY-133: 200 and 404 are answers, not errors."""
    server = RecordingServer(status_code=status)
    sirix = make_mock_sirix(server)
    assert sirix.database("db", DBType.JSON).resource("res").exists() is expected


def test_py133_exists_raises_on_any_other_status(make_mock_sirix):
    """
    PY-133: a 500 is not "the resource does not exist".

    Returning False there would turn a broken server into a missing resource, and
    a caller would go on to create something.
    """
    server = RecordingServer(status_code=500, body="boom")
    sirix = make_mock_sirix(server)
    with pytest.raises(SirixServerError):
        sirix.database("db", DBType.JSON).resource("res").exists()


# ------------------------------------------------------------------ PY-134


def test_py134_resource_delete_without_a_node_sends_no_node_id(mock_sirix):
    """PY-134: deleting the resource is not deleting a node of it."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").delete(None, None)
    request = server.only("DELETE", "/db/res")
    assert "nodeId" not in request.url.params


def test_py134_resource_delete_with_a_node_sends_the_node_id(mock_sirix):
    """PY-134: and deleting a node names it."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").delete(4, "17")
    assert server.only("DELETE", "/db/res").url.params.get_list("nodeId") == ["4"]


def test_py134_resource_delete_of_node_zero_sends_it(mock_sirix):
    """
    PY-134: node 0 is the document root, not "no node".

    Regression for the truthiness filter: `if node_id` dropped it, so a request
    meant for one node deleted the whole resource.
    """
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").delete(0, "17")
    assert server.only("DELETE", "/db/res").url.params.get_list("nodeId") == ["0"]


def test_py134_resource_create_sends_the_type_as_content_type(mock_sirix):
    """PY-134: a create is typed by what it carries."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create({"a": 1})
    request = server.only("PUT", "/db/res")
    assert request.headers["content-type"] == JSON_MEDIA
    assert json.loads(request.content) == {"a": 1}


def test_py134_resource_create_accepts_a_prepared_string(mock_sirix):
    """PY-134: a string is already serialized and must not be re-encoded."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").create('{"a": 1}')
    assert server.only("PUT", "/db/res").content == b'{"a": 1}'


def test_py134_resource_create_streams_an_iterator(mock_sirix):
    """
    PY-134: an iterator is streamed, not serialized.

    This is how a document too large to hold in memory is uploaded, so the
    branch has to stay distinguishable from the dict branch -- `json.dumps` of a
    generator raises.
    """
    server, sirix = mock_sirix

    def chunks():
        yield b'[{"a": 1},'
        yield b'{"b": 2}]'

    sirix.database("db", DBType.JSON).resource("res").create(chunks())
    assert server.only("PUT", "/db/res").content == b'[{"a": 1},{"b": 2}]'


# ------------------------------------------- read, diff and etag defaults
# These assert what the client sends when the caller says nothing, which is the
# case every quickstart hits and the one the parameter tests above skip over.


def test_read_default_does_not_ask_for_pretty_printing(mock_sirix):
    """
    PY-020 at the default: `prettyPrint` is presence-valued, so a default of
    "true" would quietly double the size of every response body.
    """
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").read(None)
    assert "prettyPrint" not in server.only("GET", "/db/res").url.params


def test_metadata_read_default_does_not_ask_for_pretty_printing(mock_sirix):
    """PY-020 at the default, on the metadata path too."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").read_with_metadata(None)
    assert "prettyPrint" not in server.only("GET", "/db/res").url.params


def test_diff_includes_data_by_default(make_mock_sirix):
    """
    PY-012 at the default: a diff without the changed data is not much of a
    diff, so `include-data` is sent as true unless it is turned off.
    """
    server = RecordingServer(json_body={"diffs": []})
    sirix = make_mock_sirix(server)
    sirix.database("db", DBType.JSON).resource("res").diff(1, 2)
    params = server.only("GET", "/db/res/diff").url.params
    assert params.get_list("include-data") == ["true"]


def test_diff_without_data_sends_false_explicitly(make_mock_sirix):
    """
    PY-012: `include-data` is a value-valued parameter, unlike `prettyPrint`, so
    turning it off means sending `false` rather than omitting it -- the server's
    own default for this one is to include the data.
    """
    server = RecordingServer(json_body={"diffs": []})
    sirix = make_mock_sirix(server)
    sirix.database("db", DBType.JSON).resource("res").diff(1, 2, include_data=False)
    params = server.only("GET", "/db/res/diff").url.params
    assert params.get_list("include-data") == ["false"]


def test_diff_error_names_the_argument_at_fault(mock_sirix):
    """
    PY-012: which of the two revisions was wrong has to be in the message.

    "must be a revision number" alone leaves the caller to guess, and the two
    arguments are adjacent positional integers.
    """
    import datetime

    server, sirix = mock_sirix
    res = sirix.database("db", DBType.JSON).resource("res")
    when = datetime.datetime(2026, 1, 1)
    with pytest.raises(ValueError, match=r"^first_revision must be"):
        res.diff(when, 2)
    with pytest.raises(ValueError, match=r"^second_revision must be"):
        res.diff(1, when)


def test_revision_zero_is_rejected_by_name(mock_sirix):
    """PY-012: revisions are 1-based, and the message says which argument."""
    server, sirix = mock_sirix
    res = sirix.database("db", DBType.JSON).resource("res")
    with pytest.raises(ValueError, match=r"^second_revision must be at least 1"):
        res.diff(1, 0)


def test_timestamp_revision_range_uses_the_timestamp_parameters(mock_sirix):
    """
    A timestamp range goes out under the server's timestamp parameter pair.

    Both elements are asserted: mutation testing found that reading the kind off
    the *second* element left every test green, because every range in the suite
    was homogeneous. A range of one of each is PY-140's business.
    """
    import datetime

    server, sirix = mock_sirix
    res = sirix.database("db", DBType.JSON).resource("res")
    first = datetime.datetime(2026, 1, 1)
    second = datetime.datetime(2026, 2, 1)
    res.read(None, revision=(first, second))
    params = server.only("GET", "/db/res").url.params
    assert "start-revision-timestamp" in params
    assert "end-revision-timestamp" in params
    assert "start-revision" not in params


def test_integer_revision_range_is_not_sent_as_timestamps(mock_sirix):
    """The other half of the same decision."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").read(None, revision=(1, 4))
    params = server.only("GET", "/db/res").url.params
    assert params.get_list("start-revision") == ["1"]
    assert params.get_list("end-revision") == ["4"]
    assert "start-revision-timestamp" not in params


def test_get_etag_asks_about_the_node_it_was_given(mock_sirix):
    """
    The precondition flow starts here: fetching the hash of the wrong node would
    make every `If-Match` request fail a precondition it should have passed.
    """
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").get_etag(7)
    assert server.only("HEAD", "/db/res").url.params.get_list("nodeId") == ["7"]


def test_client_create_resource_does_not_ask_for_dewey_ids_by_default(mock_sirix):
    """
    PY-004 at the client level: Dewey IDs cost storage and are off server-side,
    so the low-level client must not turn them on for callers who never asked.
    """
    server, sirix = mock_sirix
    sirix._client.create_resource("db", DBType.JSON, "res", '{"a": 1}')
    assert "useDeweyIDs" not in server.only("PUT", "/db/res").url.params


# ------------------------------------------------------------------ PY-138..141


@pytest.mark.parametrize(
    "db_type,expected", [(DBType.JSON, JSON_MEDIA), (DBType.XML, XML_MEDIA)]
)
def test_py138_history_sends_a_matching_accept(make_mock_sirix, db_type, expected):
    """PY-138: history returns a body, so it has to say what it will take."""
    server = RecordingServer(json_body={"history": []})
    sirix = make_mock_sirix(server)
    sirix.database("db", db_type).resource("res").history()
    assert server.only("GET", "/db/res/history").headers["accept"] == expected


@pytest.mark.parametrize(
    "db_type,expected", [(DBType.JSON, JSON_MEDIA), (DBType.XML, XML_MEDIA)]
)
def test_py138_path_summary_sends_a_matching_accept(
    make_mock_sirix, db_type, expected
):
    """PY-138: and so does the path summary."""
    server = RecordingServer(json_body={"pathSummary": []})
    sirix = make_mock_sirix(server)
    sirix.database("db", db_type).resource("res").path_summary()
    assert server.only("GET", "/db/res/pathSummary").headers["accept"] == expected


def test_py138_path_summary_revision_is_sent_when_given(make_mock_sirix):
    """PY-138: a historical path summary names its revision."""
    server = RecordingServer(json_body={"pathSummary": []})
    sirix = make_mock_sirix(server)
    sirix.database("db", DBType.JSON).resource("res").path_summary(revision=3)
    params = server.only("GET", "/db/res/pathSummary").url.params
    assert params.get_list("revision") == ["3"]


def test_py139_update_sends_node_id_insert_and_content_type(mock_sirix):
    """PY-139: the three things an update cannot be performed without."""
    from pysirix import Insert

    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").update(
        4, {"a": 1}, insert=Insert.LEFT, etag="17"
    )
    request = server.only("POST", "/db/res")
    assert request.headers["content-type"] == JSON_MEDIA
    assert request.url.params.get_list("nodeId") == ["4"]
    assert request.url.params.get_list("insert") == ["asLeftSibling"]


def test_py139_update_without_a_precondition_fetches_the_right_nodes_hash(mock_sirix):
    """
    PY-139: the implicit hash lookup must ask about the node being updated.

    Fetching another node's hash would send an `If-Match` that cannot match, so
    every update without an explicit ETag would fail its precondition -- or, worse,
    match a node the caller did not mean.
    """
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").update(4, {"a": 1}, etag=None)
    head = server.only("HEAD", "/db/res")
    assert head.url.params.get_list("nodeId") == ["4"]


def test_py139_delete_without_a_precondition_fetches_the_right_nodes_hash(mock_sirix):
    """PY-139: the same lookup on the delete path."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").delete(4, None)
    assert server.only("HEAD", "/db/res").url.params.get_list("nodeId") == ["4"]


def test_py139_delete_sends_the_type_as_content_type(mock_sirix):
    """PY-139: the delete is typed like the resource it addresses."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.XML).resource("res").delete(None, None)
    assert server.only("DELETE", "/db/res").headers["content-type"] == XML_MEDIA


def test_py140_a_mixed_revision_range_is_rejected(mock_sirix):
    """
    PY-140: one revision number and one timestamp is not a range the server can
    express.

    Before this check the kind was read off the first element and `.isoformat()`
    was then called on the second, so the caller got an `AttributeError` from
    inside the client that named neither argument.
    """
    import datetime

    server, sirix = mock_sirix
    res = sirix.database("db", DBType.JSON).resource("res")
    when = datetime.datetime(2026, 1, 1)
    with pytest.raises(ValueError, match="two revision numbers or two timestamps"):
        res.read(None, revision=(1, when))
    with pytest.raises(ValueError, match="two revision numbers or two timestamps"):
        res.read(None, revision=(when, 1))
    assert server.sent("GET", "/db/res") == []


def test_py141_update_serializes_a_json_payload(mock_sirix):
    """
    PY-141: a dict has to reach the socket as JSON text.

    httpx would refuse a dict as `content`, but a mutant that dropped the
    serialization entirely went unnoticed, because only the create path asserted
    the body.
    """
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").update(1, {"a": [1, 2]}, etag="7")
    assert json.loads(server.only("POST", "/db/res").content) == {"a": [1, 2]}


def test_py141_update_passes_a_prepared_string_through(mock_sirix):
    """PY-141: and a string is already serialized."""
    server, sirix = mock_sirix
    sirix.database("db", DBType.JSON).resource("res").update(1, '{"a": 1}', etag="7")
    assert server.only("POST", "/db/res").content == b'{"a": 1}'


def test_py141_update_serializes_an_xml_payload(mock_sirix):
    """PY-141: an XML element is serialized as XML, not as JSON."""
    import xml.etree.ElementTree as ElementTree

    server, sirix = mock_sirix
    element = ElementTree.Element("a")
    element.text = "b"
    sirix.database("db", DBType.XML).resource("res").update(1, element, etag="7")
    assert server.only("POST", "/db/res").content == b"<a>b</a>"


def test_client_global_info_asks_for_resources_by_default(mock_sirix):
    """
    PY-132 at the client level: `Sirix.get_info()` passes its own default down,
    which masked the low-level default entirely.
    """
    server, sirix = mock_sirix
    server.json_body = {"databases": []}
    sirix._client.global_info()
    assert server.only("GET", "/").url.params.get_list("withResources") == ["true"]
