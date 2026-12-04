from httpx import Client

import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, Union, List, Optional

from pysirix.constants import DBType, Insert
from pysirix.errors import include_response_text_in_errors
from pysirix.types import (
    Commit,
    InsertDiff,
    ReplaceDiff,
    UpdateDiff,
    BytesLike,
    PathSummaryNode,
)

ET.register_namespace("rest", "https://sirix.io/rest")


def build_commit_params(
    commit_message: Optional[str],
    commit_timestamp: Union[str, datetime, None],
) -> Dict[str, str]:
    """
    Commit metadata shared by resource creation, updates and server-wide queries.
    A ``datetime`` is sent in ISO-8601, the form the server parses.
    """
    params: Dict[str, str] = {}
    if commit_message is not None:
        params["commitMessage"] = commit_message
    if commit_timestamp is not None:
        params["commitTimestamp"] = (
            commit_timestamp.isoformat()
            if isinstance(commit_timestamp, datetime)
            else commit_timestamp
        )
    return params


def build_history_params(
    revisions: Optional[int],
    start_revision: Optional[int],
    end_revision: Optional[int],
) -> Dict[str, int]:
    """
    The history endpoint's two mutually exclusive pagination forms: ``revisions=N``,
    or ``startRevision`` together with ``endRevision``. Half a range, or both forms
    at once, is a client error -- the server would silently honour only one.
    """
    range_given = (start_revision is not None, end_revision is not None)
    if any(range_given) and not all(range_given):
        raise ValueError(
            "start_revision and end_revision must be given together: the server "
            "requires both halves of an explicit revision range"
        )
    if revisions is not None and any(range_given):
        raise ValueError(
            "revisions and the start_revision/end_revision range are mutually "
            "exclusive pagination forms; pass only one"
        )
    params: Dict[str, int] = {}
    if revisions is not None:
        params["revisions"] = revisions
    if start_revision is not None:
        params["startRevision"] = start_revision
        params["endRevision"] = end_revision
    return params


def build_precondition_headers(node_hash: Optional[str]) -> Dict[str, str]:
    """
    The optimistic-concurrency precondition header for a write.

    The server prefers the standard ``If-Match`` and keeps a request-``ETag`` header
    only as a documented legacy fallback, so the standard header is what pysirix
    sends. An absent or empty hash means the resource stores no hashes, and then the
    request must carry no precondition at all rather than an empty one.
    """
    return {"If-Match": node_hash} if node_hash else {}


def build_query_body(
    query: str,
    start_result_seq_index: Optional[int] = None,
    end_result_seq_index: Optional[int] = None,
    commit_message: Optional[str] = None,
    commit_timestamp: Union[str, datetime, None] = None,
    plan: Optional[bool] = None,
    plan_stage: Optional[str] = None,
) -> Dict[str, Union[str, int, bool]]:
    """
    The JSON body of a query request.

    Every optional field is included exactly when it was given: the sequence
    indices are 0-based with an inclusive window, so ``0`` is a meaningful value for
    either of them and dropping it (as a truthiness filter would) silently changes
    the requested window.
    """
    body: Dict[str, Union[str, int, bool]] = {"query": query}
    if start_result_seq_index is not None:
        body["startResultSeqIndex"] = start_result_seq_index
    if end_result_seq_index is not None:
        body["endResultSeqIndex"] = end_result_seq_index
    body.update(build_commit_params(commit_message, commit_timestamp))
    if plan is not None:
        body["plan"] = plan
    if plan_stage is not None:
        body["planStage"] = _require_plan_stage(plan_stage)
    return body


def _require_plan_stage(plan_stage: str) -> str:
    from pysirix.info import PlanStage

    try:
        return PlanStage(plan_stage.lower()).value
    except ValueError:
        raise ValueError(
            f"plan_stage must be one of {[s.value for s in PlanStage]}, "
            f"got {plan_stage!r}"
        ) from None


def unwrap_paginated_records(body, start_node_key: Optional[int]):
    """
    Return the top-level records of a paginated read, whichever envelope the server
    used for this page.

    A paginated read (``nextTopLevelNodes``) answers page one with the bare records
    and every later page -- any page whose cursor is non-zero -- with them wrapped as
    ``{"value": [...]}``. The two shapes cannot be told apart by inspection: a
    resource whose root object has a member named ``value`` produces a page-one body
    that looks exactly like the envelope. They *can* be told apart by which request
    was made, which is why this takes the cursor that was sent rather than guessing.

    :param body: the body :py:meth:`pysirix.resource.Resource.read` returned.
    :param start_node_key: the cursor that read was given, or ``None``/0 for page one.
    :return: decoded JSON records, with a cursor-page envelope removed.
    """
    if not start_node_key:
        return body
    if isinstance(body, dict) and set(body) == {"value"}:
        return body["value"]
    return body


class SyncClient:
    def __init__(self, client: Client):
        """
        The methods of this class call all SirixDB endpoints, with minimal handling.
        This class is used for synchronous calls, the :py:class:`AsyncClient` handles asynchronous calls.

        :param client: an instance of ``httpx.Client``.
        """
        self.client = client

    def global_info(self, resources: bool = True) -> List[Dict]:
        """
        Call the ``/`` endpoint with a GET request. If ``resources`` is ``True``,
        the endpoint is called with the query ``withResources=true``

        :param resources: whether to query resources as well
        :return: a ``list`` of ``dict``s, where each ``dict`` has a ``name``
                        field, a ``type`` field, and (if ``resources`` is
                        ``True``) a ``resources`` field (containing a ``list`` of names).
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        params = {}
        if resources:
            params["withResources"] = True
        resp = self.client.get("/", params=params)
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["databases"]

    def delete_all(self) -> None:
        """
        Call the ``/`` endpoint with DELETE request.
        Deletes all databases and their resources. Be careful!

        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.delete("/")
        with include_response_text_in_errors():
            resp.raise_for_status()

    def health(self) -> Dict:
        """
        Call the unauthenticated ``/health`` endpoint with a GET request.

        :return: a ``dict`` with a ``status`` field (``"UP"`` on a healthy server).
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.get("/health")
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()

    def metrics(self) -> str:
        """
        Call the unauthenticated ``/metrics`` endpoint with a GET request.

        :return: the Prometheus text exposition as a ``str``.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.get("/metrics")
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    def openapi(self) -> str:
        """
        Call the unauthenticated ``/openapi.yaml`` endpoint with a GET request.

        :return: the OpenAPI specification this server implements, as a ``str``.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.get("/openapi.yaml")
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    def create_database(self, name: str, db_type: DBType) -> None:
        """
        Call the ``/{database}`` endpoint with a PUT request

        :param name: name of the database to create.
        :param db_type: type of the database to create.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.put(name, headers={"Content-Type": db_type.value})
        with include_response_text_in_errors():
            resp.raise_for_status()

    def get_database_info(self, name: str) -> Dict:
        """
        Call the ``/{database}`` endpoint with a GET request.

        :param name: name of the database.
        :return: a ``dict`` with a ``resources`` field containing a ``list`` of resources.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.get(name, headers={"Accept": "application/json"})
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()

    def delete_database(self, name: str) -> None:
        """
        call the ``/{database}`` endpoint with a DELETE request.

        :param name: the name of the database to delete.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.delete(name)
        with include_response_text_in_errors():
            resp.raise_for_status()

    def resource_exists(self, db_name: str, db_type: DBType, name: str) -> bool:
        """
        Call the ``/{database}/{resource}`` endpoint with a HEAD request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :return: a ``bool`` indicating the existence (or lack thereof) of the resource.
        :raises: :py:class:`pysirix.SirixServerError` for server errors (5xx).
        """
        resp = self.client.head(f"{db_name}/{name}", headers={"Accept": db_type.value})
        if resp.status_code == 200:
            return True
        if resp.status_code == 404:
            return False
        # For other errors (especially 5xx), raise an exception
        with include_response_text_in_errors():
            resp.raise_for_status()
        return False  # Unreachable, but satisfies type checker

    def create_resource(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        data: BytesLike,
        hash_type: str = "NONE",
        use_dewey_ids: bool = False,
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
    ) -> str:
        """
        Call the ``/{database}/{resource}`` endpoint with a PUT request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param data: the data to initialize the database with.
        :param hash_type: the node hash type, sent as the ``hashType`` query parameter:
                ``"NONE"`` (the default), ``"ROLLING"`` or ``"POSTORDER"``. Node hashes are off by
                default; enabling them lets a deleted value be confirmed from the hashes of its
                ancestors.
        :param use_dewey_ids: whether to use DeweyIDs for node identification.
        :param commit_message: sent as ``commitMessage``.
        :param commit_timestamp: sent as ``commitTimestamp``.
        :return: a ``str`` of ``data``.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        params = {"hashType": hash_type}
        if use_dewey_ids:
            params["useDeweyIDs"] = "true"
        params.update(build_commit_params(commit_message, commit_timestamp))
        resp = self.client.put(
            f"{db_name}/{name}",
            headers={"Content-Type": db_type.value},
            params=params,
            content=data,
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    def create_resources(
        self,
        db_name: str,
        db_type: DBType,
        resources: Dict[str, Union[str, bytes]],
        hash_type: str = "NONE",
        use_dewey_ids: bool = False,
    ) -> None:
        """POST serialized documents as multipart files to ``/{database}``."""
        params = {"hashType": hash_type}
        if use_dewey_ids:
            params["useDeweyIDs"] = "true"
        files = [
            ("files", (
                name,
                data.encode("utf-8") if isinstance(data, str) else data,
                db_type.value,
            ))
            for name, data in resources.items()
        ]
        resp = self.client.post(db_name, params=params, files=files)
        with include_response_text_in_errors():
            resp.raise_for_status()

    def read_resource(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        params: Dict[str, Union[str, int]],
    ) -> Union[Dict, List, ET.Element]:
        """
        Call the ``/{database}/{resource}`` endpoint with a GET request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param params: query parameters to call the endpoint with.
        :return: either a ``dict`` or a ``xml.etree.ElementTree.Element``, depending on the database type.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.get(
            f"{db_name}/{name}", params=params, headers={"Accept": db_type.value}
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        if db_type == DBType.JSON:
            return resp.json()
        else:
            return ET.fromstring(resp.text)

    def history(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        revisions: Optional[int] = None,
        start_revision: Optional[int] = None,
        end_revision: Optional[int] = None,
    ) -> List[Commit]:
        """
        Call the ``/{database}/{resource}/history`` endpoint with a GET request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param revisions: sent as ``revisions``; see :py:meth:`pysirix.resource.Resource.history`.
        :param start_revision: sent as ``startRevision``.
        :param end_revision: sent as ``endRevision``.
        :return: a ``list`` of ``dict`` containing the history of the resource, newest first.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.get(
            f"{db_name}/{name}/history",
            params=build_history_params(revisions, start_revision, end_revision),
            headers={"Accept": "application/json"},
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["history"]

    def path_summary(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        revision: Optional[int] = None,
    ) -> List[PathSummaryNode]:
        """
        Call the ``/{database}/{resource}/pathSummary`` endpoint with a GET request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param revision: sent as ``revision``; defaults to the latest revision.
        :return: a ``list`` of :py:class:`pysirix.types.PathSummaryNode`.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        params = {}
        if revision is not None:
            params["revision"] = revision
        resp = self.client.get(
            f"{db_name}/{name}/pathSummary",
            params=params,
            headers={"Accept": "application/json"},
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["pathSummary"]

    def revert(
        self,
        db_name: str,
        name: str,
        target_revision: int,
        expected_head: Optional[int] = None,
        message: Optional[str] = None,
    ) -> Dict[str, int]:
        """POST a whole-resource restoration and return the committed revision."""
        body: Dict[str, Union[int, str]] = {"targetRevision": target_revision}
        if expected_head is not None:
            body["expectedHead"] = expected_head
        if message is not None:
            body["message"] = message
        resp = self.client.post(
            f"{db_name}/{name}/revert",
            json=body,
            headers={"Accept": "application/json"},
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()

    def diff(
        self, db_name: str, name: str, params: Dict[str, str]
    ) -> List[Dict[str, Union[InsertDiff, ReplaceDiff, UpdateDiff, int]]]:
        """
        Call the ``/{database}/{resource}/diff`` endpoint with a GET request.

        :param db_name: the name of the database.
        :param name: the name of the resource.
        :param params: the parameters required for this request.
        :return: a ``list`` of diff operations.
        """
        resp = self.client.get(f"{db_name}/{name}/diff", params=params)
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["diffs"]

    def post_query(self, query: Dict[str, Union[int, str, bool]]) -> str:
        """
        Call the ``/`` endpoint with a POST request.

        :param query: the body of the request.
        :return: the query result as a ``str``.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.post("/", json=query)
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    def get_etag(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        params: Dict[str, Union[str, int]],
    ) -> Optional[str]:
        """
        Call the ``/{database}/{resource}`` endpoint with a HEAD request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param params: the query parameters to call the endpoint with.
        :return: the value described by :py:meth:`pysirix.resource.Resource.get_etag`.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        resp = self.client.head(
            f"{db_name}/{name}", params=params, headers={"Accept": db_type.value}
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.headers.get("etag") or None

    def update(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        node_id: int,
        data: BytesLike,
        insert: Insert,
        etag: Union[str, None],
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
    ) -> str:
        """
        Call the ``/{database}/{resource}`` endpoint with a POST request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param node_id: the nodeKey of the node in relation to which the update is performed.
        :param data: the data used in the update operation.
        :param insert: the position of the update in relation to the node referenced by node_id.
        :param etag: see :py:meth:`pysirix.resource.Resource.update` for precondition handling.
        :param commit_message: sent as ``commitMessage``.
        :param commit_timestamp: sent as ``commitTimestamp``.
        :return: the resource as a ``str``.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        if not etag:
            etag = self.get_etag(db_name, db_type, name, {"nodeId": node_id})
        headers = {"Content-Type": db_type.value}
        headers.update(build_precondition_headers(etag))
        params = {"nodeId": node_id, "insert": insert.value}
        params.update(build_commit_params(commit_message, commit_timestamp))
        resp = self.client.post(
            f"{db_name}/{name}",
            params=params,
            headers=headers,
            content=data,
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    def resource_delete(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        node_id: Union[int, None],
        etag: Union[str, None],
    ) -> None:
        """
        Call the ``/{database}/{resource}`` endpoint with a DELETE request.

        :param db_name: the name of the database.
        :param db_type: the type of the database.
        :param name: the name of the resource.
        :param node_id: the nodeKey of the node to delete. ``None`` to delete the entire resource.
        :param etag: see :py:meth:`pysirix.resource.Resource.delete` for precondition handling.
        :raises: :py:class:`pysirix.SirixServerError`.
        """
        if node_id is not None and not etag:
            etag = self.get_etag(db_name, db_type, name, {"nodeId": node_id})
        headers = {"Content-Type": db_type.value}
        headers.update(build_precondition_headers(etag))
        params = {}
        if node_id is not None:
            params["nodeId"] = node_id
        resp = self.client.delete(f"{db_name}/{name}", params=params, headers=headers)
        with include_response_text_in_errors():
            resp.raise_for_status()
