# Changelog

## 1.0.0 (unreleased)

The first release that matches the SirixDB 1.0 REST API. Everything in this
repository since 0.5.3 (2021-11-17) was unreleased, so a 0.5.3 user is upgrading
across five years of server changes.

That unreleased work includes three fixes that ship here for the first time:
node hashes off by default (#31), tolerance for missing and empty `ETag`
response headers (#32), and the pagination cursor's wire name (#33). They are not
repeated below except where this release builds on them.

`CONFORMANCE.md` is the specification these changes were made against; each
requirement ID below is stated there and covered by a test named after it.

### Fixed — API drift against the 1.0 server

* **Metadata reads send `withMetaData`** (PY-001), the name the server reads.
* **The dead `hashKind` parameter is gone** (PY-003). It never existed in the
  REST API — it is a Java builder method name — so it was always ignored.
* **`diff()` takes revision numbers** (PY-012, PY-013). The endpoint parses both
  revisions as integers, so a `datetime` was a guaranteed 400; it now raises
  `ValueError` naming the argument, as does a non-increasing revision pair.
* **Falsy parameter values are no longer dropped** (PY-021). `startResultSeqIndex=0`,
  `endResultSeqIndex=0`, `nodeId=0` and `maxLevel=0` are all meaningful and are
  all sent.
* **`prettyPrint` is only sent when pretty printing is wanted** (PY-020). Any
  value enables it server-side, so `prettyPrint=false` enabled it.
* **Preconditions use the standard `If-Match` header** (PY-030). The request
  `ETag` form pysirix used is only a legacy fallback server-side.
* **`Insert.REPLACE` is refused for JSON resources** (PY-051). The server's JSON
  insertion modes are `asFirstChild`, `asLeftSibling` and `asRightSibling`; a
  JSON `replace` was a 400. Use a JSONiq `replace json value of ...` query.
* **`auth.mode=none` works** (PY-090 … PY-094). Every token field except
  `access_token` is now optional: the refresh timer read `expires_in` and
  `token_type` unconditionally, so `sirix_sync()` raised `KeyError` and the
  server's own quickstart path was unreachable from Python. No refresh is
  scheduled when there is nothing to refresh with, `token_type` defaults to
  `Bearer`, and `dispose()` is safe when no timer was ever set.
* **`JsonStore.delete_fields_by_key()` works** (PY-121). Its query bound
  `let $update := …` and then iterated `for $i in $fields`, a variable nothing
  ever bound, so the method could never have deleted anything. Every query the
  store builds is now checked for unbound variables.
* **`JsonStore.find_by_key(None)` sends no `nodeId`** (PY-120). httpx renders
  `None` as `nodeId=`, which the server reads as "no node key" only because it
  parses the value with `toLongOrNull`.
* **A mixed revision range raises `ValueError`** (PY-140). `revision=(1, a_datetime)`
  used to fail with `AttributeError: 'int' object has no attribute 'isoformat'`
  from inside the client: the kind of range was read off the first element and the
  second was then formatted as a timestamp regardless. The server has a separate
  parameter pair for each kind and cannot express a mixed range.
* `AsyncClient.get_database_info()` sends `Accept: application/json`, like the
  synchronous client.

### Added

* `history(revisions=…)` and `history(start_revision=…, end_revision=…)` (PY-014),
  the server's two pagination forms, with a client-side error for mixing them.
* `read()`/`read_with_metadata()` gained serialization options (PY-060); see the
  [Resource API reference](https://pysirix.readthedocs.io/en/latest/pysirix.html#pysirix.resource.Resource.read)
  for the Python arguments and their wire names.
* Resource creation, updates and server-wide queries gained commit metadata
  arguments (PY-041, PY-052, PY-070); see their API reference docstrings.
* `Sirix.query()` gained query-plan options (PY-071); see its API reference
  docstring for the Python arguments and accepted stages.
* `Database.create_resources()` uploads serialized JSON or XML documents via
  multipart `POST /{database}`, with hash and DeweyID options (PY-042).
* `Resource.revert()` restores a whole JSON or XML resource as a new revision,
  with optional expected-head checking and commit message (PY-085).
* `Resource.path_summary()` for `GET /{database}/{resource}/pathSummary` (PY-083),
  and the `PathSummaryNode` type (PY-102).
* `Sirix.health()`, `Sirix.metrics()` and `Sirix.openapi()` for the three
  unauthenticated endpoints (PY-080 … PY-082).
* `unwrap_paginated_records()` (PY-062), which resolves the server's two
  paginated response shapes from the cursor that was sent.
* A credentialless `sirix_sync()`/`sirix_async()` for `auth.mode=none` servers.
* `pysirix.__version__`, and `NodeType`, `MetadataType`, `PlanStage`,
  `InsertPosition` and `DataType` are exported from the package root.

### Changed

* `Metadata.hash` is typed `str` (PY-100) — the server serializes the node hash
  as a string, since it does not fit in a double.
* `NodeType` gained the fused object-member kinds the 1.0 serializer emits:
  `OBJECT_NAMED_OBJECT`, `OBJECT_NAMED_ARRAY`, `OBJECT_NAMED_STRING`,
  `OBJECT_NAMED_NUMBER`, `OBJECT_NAMED_BOOLEAN`, `OBJECT_NAMED_NULL` (PY-101).
* `Metadata` and `MetaNode` are total=False, since which fields appear depends on
  the metadata mode and on whether the resource stores hashes.
* The 1.0 hash kinds are `ROLLING` and `NONE`: `POSTORDER` is no longer documented,
  and the server answers a `hashType=POSTORDER` request with a 400. `Metadata.hash`
  now tells whether hashes are stored; `Metadata.descendantCount` is independent of
  it and present whenever the resource stores descendant counts.
* The `httpx < 0.24` upper bound is gone; `setup.py`, `requirements.txt` and
  `requirements-all.txt` agree on `httpx >= 0.23`, and CI tests that floor.

### Not added, on purpose

`POST /logout` rejects the payload its own specification documents, and cannot
revoke even when the payload is reshaped. `CONFORMANCE.md` PY-084 records the
cause; `dispose()` stops the local refresh timer.

### Infrastructure

* CI runs on pull requests, not only on pushes to `master`, and release tags
  match `v*` — tagging `v1.0.0` previously ran neither the tests nor the publish.
* `actions/checkout@v4` and `actions/setup-python@v5`; the Python matrix covers
  3.9 through 3.13.
* The test server image is pinned by digest to the 2026-12-04 1.0 development
  build, which includes multipart imports and whole-resource revert.
* PyPI publishing uses Trusted Publishing rather than a stored API token, and the
  built distributions are checked with `twine check` before upload.
* `.readthedocs.yml` is a v2 configuration; the docs build with warnings treated
  as errors.
* `tests/smoke_installed.py` exercises what `pip install pysirix` actually gets:
  a CI job builds the wheel, installs it, and round-trips a real server through
  it, which is the only way a missing module or an unresolvable console script
  shows up before a user finds it.
* Mutation testing is configured (`setup.cfg`, `[mutmut]`) over the modules the
  wire contract depends on, with the server-free conformance suite as the runner.
  Install `requirements-dev.txt` and run `make mutate`; mutation tooling is
  excluded from ordinary CI and documentation dependencies.
