from typing import Union, Awaitable, Dict

from pysirix.auth import Auth
from pysirix.constants import DBType
from pysirix.json_store import JsonStoreSync, JsonStoreAsync
from pysirix.sync_client import SyncClient
from pysirix.async_client import AsyncClient
from pysirix.resource import Resource


class Database:
    def __init__(
        self,
        database_name: str,
        database_type: DBType,
        client: Union[SyncClient, AsyncClient],
        auth: Auth,
    ):
        """
        Database access class

        This class allows for manipulation of a database

        :param database_name: the name of the database to access, or create
                if it does not yet exist
        :param database_type: the type of the database being accessed, or to
                be created if the database does not yet exist
        :param client: the :py:class:`SyncClient` or :py:class:`AsyncClient`
                instance to use for network requests
        :param auth: the :py:class:`Auth` that keeps the client authenticated.
                It is referenced to ensure that it never goes out of scope
        """
        self._client = client
        self._auth = auth

        self.database_name = database_name
        self.database_type = database_type

    def create(self) -> Union[None, Awaitable[None]]:
        """
        Create a database with the name and type of this :py:class:`Database` instance.
        """
        return self._client.create_database(self.database_name, self.database_type)

    def create_resources(
        self,
        resources: Dict[str, Union[str, bytes]],
        hash_type: str = "NONE",
        use_dewey_ids: bool = False,
    ) -> Union[None, Awaitable[None]]:
        """
        Bulk-create resources with a multipart upload, creating the database if needed.

        :param resources: resource filenames mapped to serialized JSON or XML
                documents (strings or bytes), all matching this database's type.
        :param hash_type: ``NONE`` (default), ``ROLLING`` or ``POSTORDER``.
        :param use_dewey_ids: whether to store DeweyIDs.

        Existing resource names are replaced with a new history. Imports are
        ordered; if one fails, earlier successful imports remain.
        """
        return self._client.create_resources(
            self.database_name, self.database_type, resources, hash_type, use_dewey_ids
        )

    def get_database_info(self) -> Union[Awaitable[Dict], Dict]:
        """
        Get information about the resources of this database.
        Raises a :py:class:`SirixServerError` error if the database does not exist.

        :return: a ``dict`` with the name, type, and resources (as a ``list`` of ``str``) of this database.
        :raises: :py:class:`SirixServerError`.
        """
        return self._client.get_database_info(self.database_name)

    def resource(self, resource_name: str):
        """
        Returns a :py:class:`resource` instance.

        :param resource_name: the name of the resource to access
        :return: an instance of :py:class:`Resource`.
        """
        return Resource(
            self.database_name,
            self.database_type,
            resource_name,
            self._client,
            self._auth,
        )

    def json_store(self, name: str, root: str = ""):
        """
        Returns a :py:class:`JsonStoreSync` or :py:class:`JsonStoreAsync` instance,
        depending or whether :py:func:`sirix_sync` or :py:func:`sirix_async` was used
        for initialization.

        :param name: the resource name for the store.
        :param root: where the store is located in the resource.
        :return: an instance of :py:class:`JsonStoreSync` or :py:class:`JsonStoreAsync`.
        """
        if isinstance(self._client, AsyncClient):
            return JsonStoreAsync(self.database_name, name, self._client, self._auth, root)
        else:
            return JsonStoreSync(self.database_name, name, self._client, self._auth, root)

    def delete(self) -> Union[Awaitable[None], None]:
        """
        Delete the database with the name of this :py:class:`Database` instance.
        """
        return self._client.delete_database(self.database_name)
