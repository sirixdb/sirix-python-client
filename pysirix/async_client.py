from httpx import AsyncClient as Client

import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, Union, List, Optional

from pysirix.constants import DBType, Insert
from pysirix.errors import include_response_text_in_errors
from pysirix.sync_client import (
    build_commit_params,
    build_history_params,
    build_precondition_headers,
)
from pysirix.types import (
    Commit,
    InsertDiff,
    ReplaceDiff,
    UpdateDiff,
    BytesLikeAsync,
    PathSummaryNode,
)

ET.register_namespace("rest", "https://sirix.io/rest")


class AsyncClient:
    def __init__(self, client: Client):
        """
        The methods of this class call all SirixDB endpoints, with minimal handling.
        This class is used for asynchronous calls, the :py:class:`SyncClient` handles synchronous calls.
        All methods of this class are identical to those of :py:class:`SyncClient` (with the distinction
        that the methods of this class are asynchronous), and are not documented here again.

        :param client: an instance of ``httpx.AsyncClient``.
        """
        self.client = client

    async def global_info(self, resources=True) -> List[Dict]:
        params = {}
        if resources:
            params["withResources"] = True
        resp = await self.client.get("/", params=params)
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["databases"]

    async def delete_all(self) -> None:
        resp = await self.client.delete("/")
        with include_response_text_in_errors():
            resp.raise_for_status()

    async def health(self) -> Dict:
        resp = await self.client.get("/health")
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()

    async def metrics(self) -> str:
        resp = await self.client.get("/metrics")
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    async def openapi(self) -> str:
        resp = await self.client.get("/openapi.yaml")
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    async def create_database(self, name: str, db_type: DBType) -> None:
        resp = await self.client.put(name, headers={"Content-Type": db_type.value})
        with include_response_text_in_errors():
            resp.raise_for_status()

    async def get_database_info(self, name: str) -> Dict:
        resp = await self.client.get(name, headers={"Accept": "application/json"})
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()

    async def delete_database(self, name: str) -> None:
        resp = await self.client.delete(name)
        with include_response_text_in_errors():
            resp.raise_for_status()

    async def resource_exists(self, db_name: str, db_type: DBType, name: str) -> bool:
        resp = await self.client.head(
            f"{db_name}/{name}", headers={"Accept": db_type.value}
        )
        if resp.status_code == 200:
            return True
        if resp.status_code == 404:
            return False
        # For other errors (especially 5xx), raise an exception
        with include_response_text_in_errors():
            resp.raise_for_status()
        return False  # Unreachable, but satisfies type checker

    async def create_resource(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        data: BytesLikeAsync,
        hash_type: str = "NONE",
        use_dewey_ids: bool = False,
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
    ) -> str:
        """
        Call the ``/{database}/{resource}`` endpoint with a PUT request.

        ``hash_type`` is sent as the ``hashType`` query parameter and defaults to ``"NONE"``:
        node hashes are off unless ``"ROLLING"`` or ``"POSTORDER"`` is passed explicitly.
        Enabling node hashes lets a deleted value be confirmed from the hashes of its ancestors.

        :raises: :py:class:`pysirix.SirixServerError`.
        """
        params = {"hashType": hash_type}
        if use_dewey_ids:
            params["useDeweyIDs"] = "true"
        params.update(build_commit_params(commit_message, commit_timestamp))
        resp = await self.client.put(
            f"{db_name}/{name}",
            headers={"Content-Type": db_type.value},
            params=params,
            content=data,
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    async def create_resources(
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
        resp = await self.client.post(db_name, params=params, files=files)
        with include_response_text_in_errors():
            resp.raise_for_status()

    async def read_resource(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        params: Dict[str, Union[str, int]],
    ) -> Union[Dict, List, ET.Element]:
        resp = await self.client.get(
            f"{db_name}/{name}", params=params, headers={"Accept": db_type.value}
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        if db_type == DBType.JSON:
            return resp.json()
        else:
            return ET.fromstring(resp.text)

    async def history(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        revisions: Optional[int] = None,
        start_revision: Optional[int] = None,
        end_revision: Optional[int] = None,
    ) -> List[Commit]:
        resp = await self.client.get(
            f"{db_name}/{name}/history",
            params=build_history_params(revisions, start_revision, end_revision),
            headers={"Accept": "application/json"},
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["history"]

    async def path_summary(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        revision: Optional[int] = None,
    ) -> List[PathSummaryNode]:
        params = {}
        if revision is not None:
            params["revision"] = revision
        resp = await self.client.get(
            f"{db_name}/{name}/pathSummary",
            params=params,
            headers={"Accept": "application/json"},
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["pathSummary"]

    async def revert(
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
        resp = await self.client.post(
            f"{db_name}/{name}/revert",
            json=body,
            headers={"Accept": "application/json"},
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()

    async def diff(
        self, db_name: str, name: str, params: Dict[str, str]
    ) -> List[Dict[str, Union[InsertDiff, ReplaceDiff, UpdateDiff, int]]]:
        resp = await self.client.get(f"{db_name}/{name}/diff", params=params)
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.json()["diffs"]

    async def post_query(self, query: Dict[str, Union[int, str, bool]]):
        resp = await self.client.post("/", json=query)
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    async def get_etag(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        params: Dict[str, Union[str, int]],
    ) -> Optional[str]:
        resp = await self.client.head(
            f"{db_name}/{name}", params=params, headers={"Accept": db_type.value}
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.headers.get("etag") or None

    async def update(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        node_id: int,
        data: BytesLikeAsync,
        insert: Insert,
        etag: Union[str, None],
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
    ) -> str:
        if not etag:
            etag = await self.get_etag(db_name, db_type, name, {"nodeId": node_id})
        headers = {"Content-Type": db_type.value}
        headers.update(build_precondition_headers(etag))
        params = {"nodeId": node_id, "insert": insert.value}
        params.update(build_commit_params(commit_message, commit_timestamp))
        resp = await self.client.post(
            f"{db_name}/{name}",
            params=params,
            headers=headers,
            content=data,
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
        return resp.text

    async def resource_delete(
        self,
        db_name: str,
        db_type: DBType,
        name: str,
        node_id: Union[int, None],
        etag: Union[str, None],
    ) -> None:
        if node_id is not None and not etag:
            etag = await self.get_etag(db_name, db_type, name, {"nodeId": node_id})
        headers = {"Content-Type": db_type.value}
        headers.update(build_precondition_headers(etag))
        params = {}
        if node_id is not None:
            params["nodeId"] = node_id
        resp = await self.client.delete(
            f"{db_name}/{name}", params=params, headers=headers
        )
        with include_response_text_in_errors():
            resp.raise_for_status()
