from pysirix.info import NodeType, InsertPosition, DataType
from typing import Union


try:
    from typing import TypedDict, Dict, List, Iterable

    class QueryResult(TypedDict):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.
        """

        revisionNumber: int
        revisionTimestamp: str
        revision: Union[Dict, List]

    class Commit(TypedDict):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.
        """

        revisionTimestamp: str
        revision: int
        author: str
        commitMessage: str

    class SubtreeRevision(TypedDict):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.
        """

        revisionTimestamp: str
        revisionNumber: int

    class Revision(TypedDict):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.
        """

        revisionTimestamp: str
        revisionNumber: int
        revision: Union[List, Dict, str, int, float, None]

    class InsertDiff(TypedDict, total=False):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.

        Fields ``path``, ``deweyID``, ``depth``, and ``data`` are optional depending
        on resource configuration (PathSummary and DeweyIDs).
        """

        nodeKey: int
        insertPositionNodeKey: int
        insertPosition: InsertPosition
        path: str
        deweyID: str
        depth: int
        type: str
        data: DataType

    class ReplaceDiff(TypedDict, total=False):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.

        Fields ``path``, ``deweyID``, ``depth``, and ``data`` are optional depending
        on resource configuration (PathSummary and DeweyIDs).
        """

        oldNodeKey: int
        newNodeKey: int
        path: str
        deweyID: str
        depth: int
        type: str
        data: str

    class UpdateDiff(TypedDict, total=False):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.

        Fields ``path``, ``deweyID``, ``depth``, ``name``, ``type``, and ``value``
        are optional depending on the update type and resource configuration.
        """

        nodeKey: int
        path: str
        deweyID: str
        depth: int
        name: str
        type: DataType
        value: Union[str, int, float, bool, None]

    class DeleteDiff(TypedDict, total=False):
        """
        This type is available only in python 3.8+.
        Otherwise, defaults to ``dict``.

        Fields ``path``, ``deweyID``, and ``depth`` are optional depending
        on resource configuration (PathSummary and DeweyIDs).
        """

        nodeKey: int
        path: str
        deweyID: str
        depth: int

    class Metadata(TypedDict, total=False):
        """
        ``hash`` is omitted when stored node hashes are disabled (the default for new
        resources; see :py:meth:`pysirix.resource.Resource.create`). ``descendantCount`` is
        independent of hashes: it is present whenever the resource stores descendant counts, which
        the 1.0 server does by default, including for a resource created without hashes. Older
        servers emit it only together with ``hash``.
        ``childCount`` is provided for structural nodes (``OBJECT``, ``ARRAY``, and the
        fused ``OBJECT_NAMED_OBJECT``/``OBJECT_NAMED_ARRAY`` members).

        ``hash`` is a hexadecimal ``str``. For write preconditions use
        :py:meth:`pysirix.resource.Resource.get_etag`, which explains the wire encoding.

        With ``MetadataType.KEY`` only ``nodeKey`` is present, and with
        ``MetadataType.KEYAndCHILD`` only ``nodeKey`` and ``childCount``.
        """

        nodeKey: int
        hash: str
        type: NodeType
        descendantCount: int
        childCount: int

    class MetaNode(TypedDict, total=False):
        """
        One node of a ``withMetaData`` serialization.

        ``key`` is present for object members -- both for a separate
        :py:class:`pysirix.info.NodeType` ``OBJECT_KEY`` node and for a fused
        ``OBJECT_NAMED_*`` member -- and absent for array elements and root containers.

        ``value`` is:

        * a ``list`` of :py:class:`MetaNode` if ``metadata.type`` is ``OBJECT``, ``ARRAY``,
          ``OBJECT_NAMED_OBJECT`` or ``OBJECT_NAMED_ARRAY``. For the fused member kinds the
          list is the member's children **directly**: there is no separate inner ``OBJECT``
          or ``ARRAY`` node wrapping them, so a consumer that wants the nesting back has to
          rewrap using the member's own ``metadata.childCount``. An empty container is an
          empty ``dict`` for object-shaped kinds and an empty ``list`` for array-shaped ones.
        * a :py:class:`MetaNode` if ``metadata.type`` is ``OBJECT_KEY``.
        * a ``str`` for ``STRING_VALUE``, ``OBJECT_STRING_VALUE`` and ``OBJECT_NAMED_STRING``.
        * an ``int`` or ``float`` for ``NUMBER_VALUE``, ``OBJECT_NUMBER_VALUE`` and
          ``OBJECT_NAMED_NUMBER``.
        * a ``bool`` for ``BOOLEAN_VALUE``, ``OBJECT_BOOLEAN_VALUE`` and
          ``OBJECT_NAMED_BOOLEAN``.
        * ``None`` for ``NULL_VALUE``, ``OBJECT_NULL_VALUE`` and ``OBJECT_NAMED_NULL``.
        """

        metadata: Metadata
        key: str
        value: Union[
            List[Iterable["MetaNode"]],
            Iterable["MetaNode"],
            str,
            int,
            float,
            bool,
            None,
        ]

    class PathSummaryNode(TypedDict):
        """
        One entry of a ``GET /{database}/{resource}/pathSummary`` response.
        """

        nodeKey: int
        path: str
        references: int
        level: int


except ImportError:
    from typing import Dict

    QueryResult = Dict
    Commit = Dict
    Revision = Dict
    SubtreeRevision = Dict
    InsertDiff = Dict
    ReplaceDiff = Dict
    UpdateDiff = Dict
    DeleteDiff = Dict
    Metadata = Dict
    MetaNode = Dict
    PathSummaryNode = Dict

import sys

if sys.version_info >= (3, 9):
    from collections.abc import Iterator, AsyncIterator
else:
    from typing import Iterator, AsyncIterator

BytesLike = Union[str, bytes, Iterator[bytes]]
BytesLikeAsync = Union[BytesLike, AsyncIterator[bytes]]
