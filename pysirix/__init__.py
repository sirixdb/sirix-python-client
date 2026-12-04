from typing import Optional

import httpx

from pysirix.sirix import Sirix
from pysirix.database import Database
from pysirix.resource import Resource
from pysirix.json_store import JsonStoreSync, JsonStoreAsync
from pysirix.sync_client import unwrap_paginated_records
from pysirix.constants import Insert, DBType, TimeAxisShift, MetadataType
from pysirix.errors import SirixServerError, include_response_text_in_errors
from pysirix.info import NodeType, InsertPosition, DataType, PlanStage
from pysirix.types import (
    QueryResult,
    Commit,
    Revision,
    InsertDiff,
    ReplaceDiff,
    UpdateDiff,
    DeleteDiff,
    Metadata,
    MetaNode,
    PathSummaryNode,
)

__version__ = "1.0.0"


def sirix_sync(
    username: Optional[str] = None,
    password: Optional[str] = None,
    client: Optional[httpx.Client] = None,
) -> Sirix:
    """
    :param username: the username registered with keycloak for this application.
            Omit it, together with ``password``, against a server started with
            ``auth.mode=none``, which requires no ``Authorization`` header.
    :param password: the password registered with keycloak for this application.
    :param client: an ``httpx.Client`` instance. You should instantiate the instance with
            the ``base_url`` param as the url for the sirix database.
    """
    if client is None:
        raise ValueError("client is required")
    s = Sirix(username=username, password=password, client=client)
    s.authenticate()
    return s


async def sirix_async(
    username: Optional[str] = None,
    password: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Sirix:
    """
    :param username: the username registered with keycloak for this application.
            Omit it, together with ``password``, against a server started with
            ``auth.mode=none``, which requires no ``Authorization`` header.
    :param password: the password registered with keycloak for this application.
    :param client: an ``httpx.AsyncClient`` instance. You should instantiate the instance with
            the ``base_url`` param as the url for the sirix database.
    """
    if client is None:
        raise ValueError("client is required")
    s = Sirix(username=username, password=password, client=client)
    await s.authenticate()
    return s


__all__ = [
    "__version__",
    "sirix_sync",
    "sirix_async",
    "Sirix",
    "SirixServerError",
    "include_response_text_in_errors",
    "Database",
    "Resource",
    "JsonStoreSync",
    "JsonStoreAsync",
    "Insert",
    "DBType",
    "unwrap_paginated_records",
    "MetadataType",
    "QueryResult",
    "Commit",
    "Revision",
    "InsertDiff",
    "ReplaceDiff",
    "UpdateDiff",
    "DeleteDiff",
    "Metadata",
    "MetaNode",
    "PathSummaryNode",
    "NodeType",
    "InsertPosition",
    "DataType",
    "PlanStage",
    "TimeAxisShift",
]
