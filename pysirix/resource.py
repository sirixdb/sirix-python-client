import json
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import datetime

from typing import Union, Dict, Tuple, Awaitable, Optional, List

from pysirix.auth import Auth
from pysirix.constants import Insert, Revision, DBType, MetadataType

from pysirix.sync_client import SyncClient, unwrap_paginated_records
from pysirix.async_client import AsyncClient
from pysirix.types import Commit, PathSummaryNode


def _resolve_pagination_cursor(
    start_node_key: Optional[int], top_level_skip_last_node: Optional[int]
) -> Optional[int]:
    """
    Resolve the single ``startNodeKey`` pagination cursor from its current name and
    its deprecated alias.

    ``top_level_skip_last_node`` was pysirix's name for the cursor while the server
    called the parameter ``lastTopLevelNodeKey``; the server renamed it to
    ``startNodeKey``, so the Python parameter follows. Two names for one wire
    parameter must not silently disagree.
    """
    if (
        start_node_key is not None
        and top_level_skip_last_node is not None
        and start_node_key != top_level_skip_last_node
    ):
        raise ValueError(
            "start_node_key and top_level_skip_last_node are the same pagination "
            "cursor and were given different values; pass only start_node_key"
        )
    return start_node_key if start_node_key is not None else top_level_skip_last_node


class Resource:
    def __init__(
        self,
        db_name: str,
        db_type: DBType,
        resource_name: str,
        client: Union[SyncClient, AsyncClient],
        auth: Auth,
    ):
        """
        Resource access class.

        This class allows for manipulation of a resource

        :param db_name: the name of the database this resource belongs to.
        :param db_type: the type of data the database can hold.
        :param resource_name: the name of the resource being accessed, or to
                be created if the resource does not yet exist
        :param client: the :py:class:`SyncClient` or :py:class:`AsyncClient`
                instance to use for network requests
        :param auth: the :py:class:`Auth` that keeps the client authenticated.
                It is referenced to ensure that it never goes out of scope
        """
        self.db_name = db_name
        self.db_type = db_type
        self.resource_name = resource_name
        self._client = client
        self._auth = auth

    def create(
        self,
        data: Union[str, Dict, ET.Element],
        hash_type: str = "NONE",
        use_dewey_ids: bool = False,
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
    ):
        """
        :param data: the data with which to initialize the resource.
                May be an instance of ``dict``, or an instance of
                ``xml.etree.ElementTree.Element`` (depending on the database type),
                or a ``str`` of properly formed json or xml.
        :param hash_type: the node hash type of the new resource: ``"NONE"`` (the default),
                ``"ROLLING"`` or ``"POSTORDER"``. Node hashes are off by default.
                Hashes are an explicit choice: while they are enabled, a deleted value can still
                be confirmed from the hashes of its ancestors, and a resource that stores hashes
                cannot later be erased without residue. Leaving them off also removes the hash work
                on every commit. Only resources that store hashes carry an ``ETag``, so
                :py:meth:`get_etag` and the ``If-Match`` precondition are meaningful
                only for those.
        :param use_dewey_ids: whether to use DeweyIDs for node identification.
        :param commit_message: the commit message to record with the created revision.
        :param commit_timestamp: the commit timestamp to record with the created revision,
                as a ``datetime`` or an ISO-8601 ``str``. Supplying it also enables custom
                commit timestamps for the resource.
        """
        data = (
            data
            if type(data) is str or isinstance(data, Iterator)
            else json.dumps(data)
            if self.db_type == DBType.JSON
            else ET.tostring(data)
        )
        return self._client.create_resource(
            self.db_name,
            self.db_type,
            self.resource_name,
            data,
            hash_type,
            use_dewey_ids,
            commit_message,
            commit_timestamp,
        )

    def exists(self):
        """
        Sends a ``head`` request to determine whether or not this store/resource already exists.

        :return: a ``bool`` corresponding to the existence of the store.
        """
        return self._client.resource_exists(
            self.db_name, self.db_type, self.resource_name
        )

    def read(
        self,
        node_id: Union[int, None],
        revision: Union[Revision, Tuple[Revision, Revision], None] = None,
        max_level: Union[int, None] = None,
        top_level_limit: Optional[int] = None,
        top_level_skip_last_node: Optional[int] = None,
        start_node_key: Optional[int] = None,
        number_of_nodes: Optional[int] = None,
        max_children: Optional[int] = None,
        pretty_print: bool = False,
    ) -> Union[Union[dict, ET.Element], Awaitable[Union[dict, ET.Element]]]:
        """
        Read the node (and its sub-nodes) corresponding to ``node_id``.

        :param node_id: the nodeKey corresponding to the node to read, if ``None``,
                        the entire resource is read.
        :param revision: the revision to read from, defaults to latest.
        :param max_level: the maximum depth for reading sub-nodes, defaults to latest.
        :param top_level_limit: the maximum number of top level nodes to return,
                sent as ``nextTopLevelNodes`` (used for paging; JSON only).
        :param top_level_skip_last_node: deprecated alias for ``start_node_key``.
        :param start_node_key: the paging cursor -- the node key of the last top level
                node of the previous page -- sent as ``startNodeKey`` (JSON only).
        :param number_of_nodes: a hard cap on the number of nodes serialized,
                sent as ``numberOfNodes`` (JSON only).
        :param max_children: the maximum number of children serialized per structural
                node, sent as ``maxChildren`` (JSON only).
        :param pretty_print: whether to ask the server to indent its output (JSON only).
                ``prettyPrint`` is a presence-valued parameter server-side -- any value at
                all enables it -- so it is sent only when this is true.
        :return: either a ``dict`` or an instance of ``xml.etree.ElementTree.Element``,
                        depending on the database type of this resource. The body is
                        returned as the server sent it.

                        A paginated read is the one case where the server's shape is not
                        uniform: page one (no cursor, or cursor 0) answers with the bare
                        top-level records, while a page with a non-zero cursor wraps them
                        as ``{"value": [...]}``. The two cannot be told apart by looking
                        at the body -- a root object with a member named ``value``
                        produces a page one that is shaped like the envelope -- so pysirix
                        does not guess. Pass the result and the cursor you sent to
                        :py:func:`pysirix.unwrap_paginated_records` to get the records
                        either way. A metadata read (:py:meth:`read_with_metadata`) is
                        unaffected: its shape is the same on every page.
        """
        params = self._build_read_params(
            node_id,
            revision,
            max_level,
            top_level_limit,
            top_level_skip_last_node,
            start_node_key,
            number_of_nodes,
            max_children,
            pretty_print,
        )
        return self._client.read_resource(
            self.db_name, self.db_type, self.resource_name, params
        )

    def read_with_metadata(
        self,
        node_id: Union[int, None],
        revision: Union[Revision, Tuple[Revision, Revision], None] = None,
        meta_type: MetadataType = MetadataType.ALL,
        max_level: Optional[int] = None,
        top_level_limit: Optional[int] = None,
        top_level_skip_last_node: Optional[int] = None,
        start_node_key: Optional[int] = None,
        number_of_nodes: Optional[int] = None,
        max_children: Optional[int] = None,
        pretty_print: bool = False,
    ):
        """
        Read the node (and its sub-nodes) corresponding to ``node_id``, with metadata for each node.

        The metadata parameter is sent as ``withMetaData`` -- the name the server reads.

        :param node_id: the nodeKey corresponding to the node to read, if ``None``,
                        the entire resource is read.
        :param revision: the revision to read from, defaults to latest.
        :param meta_type: the type of metadata to return, defaults to all.
        :param max_level: the maximum depth for reading sub-nodes, defaults to latest.
        :param top_level_limit: see :py:meth:`read`.
        :param top_level_skip_last_node: deprecated alias for ``start_node_key``.
        :param start_node_key: see :py:meth:`read`.
        :param number_of_nodes: see :py:meth:`read`.
        :param max_children: see :py:meth:`read`.
        :param pretty_print: see :py:meth:`read`.
        :return: a :py:class:`pysirix.types.MetaNode`, or an awaitable resolving to one.
        """
        params = self._build_read_params(
            node_id,
            revision,
            max_level,
            top_level_limit,
            top_level_skip_last_node,
            start_node_key,
            number_of_nodes,
            max_children,
            pretty_print,
        )
        params["withMetaData"] = meta_type.value
        return self._client.read_resource(
            self.db_name, self.db_type, self.resource_name, params
        )

    @staticmethod
    def _build_read_params(
        node_id: Union[int, None],
        revision: Union[Revision, Tuple[Revision, Revision], None] = None,
        max_level: Union[int, None] = None,
        top_level_limit: Optional[int] = None,
        top_level_skip_last_node: Optional[int] = None,
        start_node_key: Optional[int] = None,
        number_of_nodes: Optional[int] = None,
        max_children: Optional[int] = None,
        pretty_print: bool = False,
    ) -> Dict[str, Union[str, int]]:
        """
        Helper method to build a parameters ``dict`` for reading a resource.
        """
        cursor = _resolve_pagination_cursor(start_node_key, top_level_skip_last_node)
        params: Dict[str, Union[str, int]] = {}
        if node_id is not None:
            params["nodeId"] = node_id
        if max_level is not None:
            params["maxLevel"] = max_level
        if top_level_limit is not None:
            params["nextTopLevelNodes"] = top_level_limit
        if cursor is not None:
            params["startNodeKey"] = cursor
        if number_of_nodes is not None:
            params["numberOfNodes"] = number_of_nodes
        if max_children is not None:
            params["maxChildren"] = max_children
        if pretty_print:
            # Presence-valued server-side: any value enables it, so "false" would too.
            params["prettyPrint"] = "true"
        if revision is not None:
            if isinstance(revision, tuple):
                start, end = revision
                # The server has one pair of parameters for revision numbers and
                # another for timestamps; a range cannot be half of each. Mixing
                # them used to read the kind off the first element and then call
                # `.isoformat()` on the second, so a mixed range died with an
                # AttributeError naming neither argument.
                if isinstance(start, datetime) != isinstance(end, datetime):
                    raise ValueError(
                        "a revision range must be two revision numbers or two "
                        f"timestamps, not one of each; got {start!r} and {end!r}"
                    )
                if isinstance(start, datetime):
                    params["start-revision-timestamp"] = start.isoformat()
                    params["end-revision-timestamp"] = end.isoformat()
                else:
                    params["start-revision"] = start
                    params["end-revision"] = end
            elif isinstance(revision, datetime):
                params["revision-timestamp"] = revision.isoformat()
            else:
                params["revision"] = revision
        return params

    def history(
        self,
        revisions: Optional[int] = None,
        start_revision: Optional[int] = None,
        end_revision: Optional[int] = None,
    ) -> Union[List[Commit], Awaitable[List[Commit]]]:
        """
        Get a ``list`` of the commits/revisions of this resource, newest first.

        The server offers two mutually exclusive pagination forms: the most recent
        ``revisions`` entries, or the inclusive ``start_revision``..``end_revision``
        range. Passing both forms, or half a range, raises ``ValueError``.

        :param revisions: return only the most recent this many revisions.
        :param start_revision: the first revision of an explicit range.
        :param end_revision: the last revision of an explicit range.
        :return: a ``list`` of ``dict`` of the form :py:class:`pysirix.Commit`.
        """
        return self._client.history(
            self.db_name,
            self.db_type,
            self.resource_name,
            revisions,
            start_revision,
            end_revision,
        )

    def path_summary(
        self, revision: Optional[int] = None
    ) -> Union[List[PathSummaryNode], Awaitable[List[PathSummaryNode]]]:
        """
        Get the path summary -- the distinct paths present in the resource -- of a
        revision of this resource. EXPERIMENTAL, server-side: a resource built
        without a path summary returns an empty list.

        :param revision: the revision to read the path summary of, defaults to latest.
        :return: a ``list`` of :py:class:`pysirix.types.PathSummaryNode`.
        """
        return self._client.path_summary(
            self.db_name, self.db_type, self.resource_name, revision
        )

    def diff(
        self,
        first_revision: int,
        second_revision: int,
        node_id: Optional[int] = None,
        max_depth: Optional[int] = None,
        include_data: bool = True,
    ):
        """
        Diff two revisions of this resource.

        Both revisions must be revision *numbers*: the server parses them with its
        integer parameter helper, so a timestamp is a guaranteed 400 and is rejected
        here instead. ``1 <= first_revision < second_revision`` is likewise a server
        constraint, checked here so the error names the offending argument.

        :param first_revision: the older revision number.
        :param second_revision: the newer revision number.
        :param node_id: restrict the diff to the subtree rooted at this node key,
                sent as ``startNodeKey``.
        :param max_depth: restrict the diff to nodes at most this deep below the start node.
        :param include_data: embed serialized subtree data for inserts and replaces.
        :return: a ``list`` of diff operations.
        :raises ValueError: if a revision is not a usable revision number.
        """
        params = {
            "first-revision": _require_revision_number(
                first_revision, "first_revision"
            ),
            "second-revision": _require_revision_number(
                second_revision, "second_revision"
            ),
        }
        if params["first-revision"] >= params["second-revision"]:
            raise ValueError(
                "first_revision must be less than second_revision, got "
                f"{params['first-revision']} and {params['second-revision']}"
            )
        if node_id is not None:
            params["startNodeKey"] = node_id
        if max_depth is not None:
            params["maxDepth"] = max_depth
        params["include-data"] = "true" if include_data else "false"
        return self._client.diff(self.db_name, self.resource_name, params)

    def get_etag(
        self, node_id: int
    ) -> Union[Optional[str], Awaitable[Optional[str]]]:
        """
        Get the ETag of a given node.

        The ETag is the node's hash, so it is only meaningful for resources created with node
        hashes enabled (``hash_type="ROLLING"`` or ``"POSTORDER"``). Node hashes are off by default;
        for such a resource the server returns no ETag (or an empty one).

        :param node_id: the nodeKey corresponding to which the ETag should be returned.
        :return: the ``str`` ETag, or ``None`` if the server sent no (or an empty) ETag.
        """
        params = {"nodeId": node_id}
        return self._client.get_etag(
            self.db_name, self.db_type, self.resource_name, params
        )

    def update(
        self,
        node_id: int,
        data: Union[str, ET.Element, Dict],
        insert: Insert = Insert.CHILD,
        etag: Optional[str] = None,
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
    ) -> Union[str, Awaitable[str]]:
        """
        Update a resource.

        :param node_id: the nodekey in reference to which the update should be performed.
        :param data: the updated data, can be of type ``str``, ``dict``, or
                ``xml.etree.ElementTree.Element``
        :param insert: the position of the update in relation to the node referenced by node_id.
                :py:attr:`pysirix.Insert.REPLACE` is XML-only -- the server's JSON insertion
                modes are ``asFirstChild``, ``asLeftSibling`` and ``asRightSibling`` -- so
                using it on a JSON resource raises ``ValueError``.
        :param etag: the node hash of the node referenced by node_id. If omitted or empty,
                fetch it using :py:meth:`get_etag`. Sent as the standard ``If-Match``
                request header, and only when a non-empty hash is supplied or fetched;
                otherwise the update carries no precondition, which is what a resource
                without stored hashes requires.
        :param commit_message: the commit message to record with the new revision.
        :param commit_timestamp: the commit timestamp to record with the new revision,
                as a ``datetime`` or an ISO-8601 ``str``.
        :raises ValueError: if ``insert`` is not an insertion mode this resource type accepts.
        """
        if self.db_type == DBType.JSON and insert == Insert.REPLACE:
            raise ValueError(
                "Insert.REPLACE is not a JSON insertion mode; the server accepts "
                "asFirstChild, asLeftSibling and asRightSibling for JSON resources. "
                "Use a JSONiq 'replace json value of ...' query instead"
            )
        data = (
            data
            if type(data) is str
            else json.dumps(data)
            if self.db_type == DBType.JSON
            else ET.tostring(data)
        )
        return self._client.update(
            self.db_name,
            self.db_type,
            self.resource_name,
            node_id,
            data,
            insert,
            etag,
            commit_message,
            commit_timestamp,
        )

    def query(
        self,
        query: str,
        start_result_seq_index: Optional[int] = None,
        end_result_seq_index: Optional[int] = None,
    ):
        """
        Execute a custom query on this resource.
        The ``start_result_seq_index`` and ``end_result_seq_index`` can be used for pagination.
        Both are 0-based and the window is inclusive, so ``0`` is a meaningful value for
        either and is sent rather than dropped.

        :param query: the query ``str`` to execute.
        :param start_result_seq_index: the first index of the results from which to return, defaults to first.
        :param end_result_seq_index: the last index of the results to return, defaults to last.
        :return: the query result.
        """
        params: Dict[str, Union[str, int]] = {"query": query}
        if start_result_seq_index is not None:
            params["startResultSeqIndex"] = start_result_seq_index
        if end_result_seq_index is not None:
            params["endResultSeqIndex"] = end_result_seq_index
        return self._client.read_resource(
            self.db_name, self.db_type, self.resource_name, params
        )

    def delete(
        self, node_id: Union[int, None], etag: Union[str, None]
    ) -> Union[None, Awaitable[None]]:
        """
        Delete a node in a resource, or, if ``node_id`` is specified as ``None``,
        delete the entire resource.

        :param node_id: an ``int`` corresponding to the node to delete.
                        Should be specified as none to delete the entire resource.
        :param etag: the node hash of the node to delete. If ``None`` or empty and a node
                is specified, fetch it using :py:meth:`get_etag`. Request header
                handling follows the precondition policy described in :py:meth:`update`.
        """
        return self._client.resource_delete(
            self.db_name, self.db_type, self.resource_name, node_id, etag
        )


def _require_revision_number(revision, name: str) -> int:
    """
    Coerce a diff revision argument to a revision number, or say why it cannot be.
    """
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise ValueError(
            f"{name} must be a revision number; the diff endpoint takes revision "
            f"numbers only, not timestamps, and got {revision!r}. Resolve a timestamp "
            "to a revision number with Resource.history() first"
        )
    if revision < 1:
        raise ValueError(f"{name} must be at least 1, got {revision}")
    return revision
