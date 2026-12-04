from datetime import datetime
from typing import Dict, List, Union, Coroutine, Optional

import httpx

from pysirix.sync_client import SyncClient, build_query_body
from pysirix.async_client import AsyncClient
from pysirix.auth import Auth
from pysirix.database import Database

from pysirix.constants import DBType


class Sirix:
    def __init__(
        self,
        username: Optional[str],
        password: Optional[str],
        client: Union[httpx.Client, httpx.AsyncClient],
    ):
        """
        SirixDB access class.
        This class is the entrypoint for manipulating data with SirixDB.

        :param username: the username registered with keycloak for this application,
                or ``None`` against a server started with ``auth.mode=none``.
        :param password: the password registered with keycloak for this application,
                or ``None`` against a server started with ``auth.mode=none``.
        :param client: the ``httpx.Client`` or ``httpx.AsyncClient`` to use.
        """
        self._credentialless = username is None and password is None
        if isinstance(client, httpx.Client):
            self._client = SyncClient(client)
            self._auth = Auth(username, password, client, False)
        else:
            self._client = AsyncClient(client)
            self._auth = Auth(username, password, client, True)

    def authenticate(self):
        """
        Call the authenticate endpoint. Must be called before any other calls are made.
        This is done internally by :py:func:`sirix_sync` or by :py:func:`sirix_async`.

        With no credentials -- which only a server started with ``auth.mode=none``
        accepts, since it requires no ``Authorization`` header at all -- the token
        endpoint is not called.
        """
        if self._credentialless:
            return None if not self._is_async else _completed()
        return self._auth.authenticate()

    @property
    def _is_async(self) -> bool:
        return isinstance(self._client, AsyncClient)

    def dispose(self):
        """
        Remove the authentication timer.
        """
        self._auth.dispose()

    def database(self, database_name: str, database_type: DBType):
        """
        Returns a :py:class:`Database` instance.

        :param database_name: the name of the database to access.
        :param database_type: the type of the database to access.
        """
        return Database(database_name, database_type, self._client, self._auth)

    def get_info(
        self, resources: bool = True
    ) -> Union[Coroutine, List[Dict[str, str]]]:
        """
        Returns a list of database names and types, and (optionally) a list their resources as well.

        :param resources: whether or not to include resource information
        :return: a ``list`` of ``dicts``, where each ``dict`` has a ``name`` field, a ``type`` field,
                        and (if resources is ``True``) a ``resources`` field (containing a ``list`` of names).
        """
        return self._client.global_info(resources)

    def health(self) -> Union[Coroutine, Dict]:
        """
        Call the unauthenticated ``/health`` endpoint.

        :return: a ``dict`` with a ``status`` field, ``"UP"`` on a healthy server.
        """
        return self._client.health()

    def metrics(self) -> Union[Coroutine, str]:
        """
        Call the unauthenticated ``/metrics`` endpoint.

        :return: the Prometheus text exposition as a ``str``.
        """
        return self._client.metrics()

    def openapi(self) -> Union[Coroutine, str]:
        """
        Call the unauthenticated ``/openapi.yaml`` endpoint.

        :return: the OpenAPI specification this server implements, as a ``str``.
                It is the authoritative contract for the server actually being
                talked to, so it is the right thing to check a client against.
        """
        return self._client.openapi()

    def query(
        self,
        query: str,
        start_result_seq_index: Optional[int] = None,
        end_result_seq_index: Optional[int] = None,
        commit_message: Optional[str] = None,
        commit_timestamp: Union[str, datetime, None] = None,
        plan: Optional[bool] = None,
        plan_stage: Optional[str] = None,
    ):
        """
        Execute a custom query on SirixDB.
        Unlike the query method on :py:class:`Resource`, queries executed with this method
        potentially access the entirety of the SirixDB server.
        The ``start_result_seq_index`` and ``end_result_seq_index`` can be used for pagination;
        both are 0-based and the window is inclusive, so ``0`` is a meaningful value for
        either and is sent rather than dropped.

        :param query: the query ``str`` to execute.
        :param start_result_seq_index: the first index of the results from which to return, defaults to first.
        :param end_result_seq_index: the last index of the results to return, defaults to last.
        :param commit_message: the commit message to record, for an updating query.
        :param commit_timestamp: the commit timestamp to record, for an updating query.
        :param plan: whether to include the compiled query plan in the response
                (EXPERIMENTAL, server-side; JSON output only).
        :param plan_stage: which plan stage to include: ``"parsed"``, ``"optimized"``,
                ``"both"`` or ``"candidates"``.
        :return: the query result.
        :raises ValueError: if ``plan_stage`` is not one the server accepts.
        """
        return self._client.post_query(
            build_query_body(
                query,
                start_result_seq_index,
                end_result_seq_index,
                commit_message,
                commit_timestamp,
                plan,
                plan_stage,
            )
        )

    def delete_all(self) -> Union[Coroutine, None]:
        """
        Deletes all databases and resources in the SirixDB server. Be careful!
        """
        return self._client.delete_all()


async def _completed() -> None:
    """An awaitable that does nothing, for the async no-op paths."""
    return None
