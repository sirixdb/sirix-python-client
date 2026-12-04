"""
Conformance: the JsonStore layer.

There is no store on the SirixDB server -- it is an abstraction over one resource
-- so what is checked here is the requests and the JSONiq queries the store
builds. The queries are asserted as text because a malformed one is a 400 that
says nothing about which method produced it.
"""
import re

import pytest

from pysirix import DBType

from .conftest import RecordingServer


@pytest.fixture
def store(mock_sirix):
    server, sirix = mock_sirix
    return server, sirix.database("db", DBType.JSON).json_store("res")


# ------------------------------------------------------------------ PY-120


def test_py120_find_by_key_none_sends_no_node_id(store):
    """
    PY-120: reading the whole store must not send an empty nodeId.

    Regression: the parameter dict always carried `nodeId`, and httpx renders
    `None` as `nodeId=`. The server tolerates that today only because it parses
    the value with `toLongOrNull`.
    """
    server, s = store
    s.find_by_key(None)
    request = server.only("GET", "/db/res")
    assert "nodeId" not in request.url.params
    assert b"nodeId" not in request.url.query


def test_py120_find_by_key_sends_the_node_id_it_was_given(store):
    """PY-120: a real node key is still sent."""
    server, s = store
    s.find_by_key(4)
    assert server.only("GET", "/db/res").url.params.get_list("nodeId") == ["4"]


def test_py120_find_by_key_zero_is_sent(store):
    """PY-120: node key 0 is the document root, not "no node key"."""
    server, s = store
    s.find_by_key(0)
    assert server.only("GET", "/db/res").url.params.get_list("nodeId") == ["0"]


# ------------------------------------------------------------------ PY-121


def _bound_and_used_variables(query: str):
    """
    The variables a JSONiq query binds, and the ones it mentions.

    Binding forms used by the store's queries: ``let $x :=``, ``for $x in``, the
    positional ``for $x at $p in``, a ``declare function`` parameter list, and the
    context item ``$$``.
    """
    bound = set(re.findall(r"(?:let|for)\s+\$(\w+)", query))
    bound |= set(re.findall(r"\bat\s+\$(\w+)", query))
    for params in re.findall(r"declare\s+(?:%updating\s+)?function[^(]*\(([^)]*)\)", query):
        bound |= set(re.findall(r"\$(\w+)", params))
    used = set(re.findall(r"\$(\w+)", query))
    return bound, used


@pytest.mark.parametrize(
    "call",
    [
        lambda s: s.delete_fields_by_key(1, ["a", "b"]),
        lambda s: s.delete_field({"a": 1}, ["b"]),
        lambda s: s.delete_records({"a": 1}),
        lambda s: s.update_by_key(1, {"a": 2}),
        lambda s: s.update_many({"a": 1}, {"b": 2}),
        lambda s: s.insert_one({"a": 1}),
        lambda s: s.insert_many([{"a": 1}]),
    ],
)
def test_py121_store_queries_bind_every_variable_they_use(store, call):
    """
    PY-121: a query that iterates an unbound variable is a 400 nobody can read.

    Regression: `delete_fields_by_key` bound `$update` and then iterated
    `$fields`, so it could never have worked.
    """
    import json

    server, s = store
    call(s)
    for request in server.sent("POST", "/"):
        query = json.loads(request.content)["query"]
        bound, used = _bound_and_used_variables(query)
        unbound = used - bound
        assert not unbound, f"unbound in {query!r}: {sorted(unbound)}"
