# sirix-python-client

### The home of the SirixDB python client

`pysirix` is the Python SDK for [SirixDB](https://sirix.io), a temporal,
versioned document store for JSON and XML. It supports both sync and async
programs.

Every request this client builds is checked against the REST contract the
SirixDB server publishes (`GET /openapi.yaml`); [`CONFORMANCE.md`](CONFORMANCE.md)
states those requirements with stable IDs and names the test that covers each.

The api docs can be found [here](https://pysirix.readthedocs.io/).
The api docs can also be built locally with the following:
```bash
cd docs
make html
```

## Installing

```bash
pip install pysirix
```

Requires Python 3.9+ and httpx 0.23 or newer.

## Some example code

```python
from pysirix import sirix_sync, DBType, Insert
from httpx import Client

client = Client(base_url="http://localhost:9443")
sirix = sirix_sync("admin", "admin", client)

db = sirix.database("json-diff", DBType.JSON)
db.create()

resource = db.resource("json-resource")
resource.create(
    {
        "foo": ["bar", None, 2.33],
        "bar": {"hello": "world", "helloo": True},
        "baz": "hello",
        "tada": [{"foo": "bar"}, {"baz": False}, "boo", {}, []]
    }
)

resource.update(4, {"new": "stuff"}, insert=Insert.RIGHT)
```

Or with async support:
```python
import asyncio

from pysirix import sirix_async, DBType, Insert
from httpx import AsyncClient


async def main():
    async with AsyncClient(base_url="http://localhost:9443") as client:
        sirix = await sirix_async("admin", "admin", client)

        db = sirix.database("json-diff", DBType.JSON)
        await db.create()

        resource = db.resource("json-resource")
        await resource.create({"foo": ["bar", None, 2.33]})
        await resource.update(4, {"new": "stuff"}, insert=Insert.RIGHT)


asyncio.run(main())
```

A server started with `auth.mode=none` requires no credentials at all:

```python
sirix = sirix_sync(client=Client(base_url="http://localhost:9443"))
```

## Node hashes

Node hashes are **off by default**: `resource.create(...)` sends `hashType=NONE`,
matching the server default. Enable them explicitly with
`resource.create(data, hash_type="ROLLING")`. SirixDB 1.0 supports `ROLLING` and
`NONE` and refuses other kinds, including the removed `POSTORDER`, with a 400.
Older servers may still accept `POSTORDER`. Be aware that while hashes are enabled
a deleted value can still be confirmed from the hashes of its ancestors.

Hashes are what the `ETag`/`If-Match` optimistic-concurrency flow is built on, so
`get_etag()` returns `None` and `update()`/`delete()` send no precondition for a
resource created with `NONE`. With `NONE`, JSON containers have no stored subtree
hash aggregates (`sdb:hash` returns zero for them), so hash-based diff shortcuts
require explicit opt-in. Primitive leaves still derive hashes from their own
content, so `history` and `history_embed` can detect their value changes even
with `NONE`; detecting changes within a container through these methods requires
stored hashes.

## Paging through top-level records

A paginated read answers page one with the bare records and every later page with
them wrapped as `{"value": [...]}`. The two shapes cannot be told apart by
looking at the body, so pysirix does not guess — pass the cursor you sent along
with the body:

```python
from pysirix import unwrap_paginated_records

cursor = None  # First page; use its last record's node key for the next page.
page = resource.read(None, top_level_limit=10, top_level_skip_last_node=cursor)
records = unwrap_paginated_records(page, cursor)
```

A metadata read (`read_with_metadata`) is uniform across pages and needs no
unwrapping.

## Bulk imports and restoring revisions

Upload serialized documents under resource filenames; all files use the database's
type. The server creates the database if needed. Existing resources are replaced
with a new history; if an import fails, earlier successful imports remain.

```python
db.create_resources({"alpha": '[1, 2]', "beta": '{"name": "example"}'})
```

Restore a whole resource as a new revision while checking the current head:

```python
result = resource.revert(1, expected_head=2, message="restore original")
```

The result is `{"revision": 3, "previousHead": 2}`. Revert preserves existing
revisions and works for JSON and XML. A stale expected
head raises `SirixServerError` with status 409. It appends a revision even when
restoring the current head; inspect history before retrying an ambiguous network
failure. Both operations also support async sessions with `await`.

## Running the tests

The conformance tests need nothing but Python:

```bash
pip install -r requirements-all.txt
python -m pytest tests/test_conformance_*.py
```

The end-to-end tests need a SirixDB and a Keycloak, which `test.sh` starts with
Docker Compose; they are skipped, not failed, when no server answers:

```bash
bash test.sh
python -m pytest --cov=pysirix --cov-config=.coveragerc -v
```

Mutation testing is a separate development task. Its dependency is excluded from
ordinary CI and documentation installs. The configured mutmut 2 runner uses the
server-free conformance tests:

```bash
python3 -m pip install -r requirements-dev.txt
make mutate
mutmut results
```

# pysirix-shell

## Installing

If you are not installing pysirix as part of a project, the
preferred install method is to use [pipx](https://github.com/pipxproject/pipx/):

```sh
pipx install pysirix
```

## Configuring

In your home directory, create a folder named `pysirix-shell`, and create a file named `config.json` in this folder. This file will hold the configuration for the shell. It should have the following form:

```json
{
    "localhost": {
        "url": "http://localhost:9443",
        "username": "admin",
        "timeout": 4
    },
    "cloud": {
        "url": "https://sirix-demo.com:9443",
        "username": "administrator"
    }
}
```

The timeout field is optional, and defaults to 5 (seconds).
