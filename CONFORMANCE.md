# pysirix REST conformance specification

This document is the specification pysirix 1.0 is tested against. Every
requirement has a stable ID; `tests/test_conformance_*.py` names the ID it
covers, so a requirement can never quietly lose its test.

**Oracle.** The SirixDB REST contract as published by the server itself:
`bundles/sirix-rest-api/src/main/resources/openapi.yaml` in the `sirixdb/sirix`
repository, served at runtime as `GET /openapi.yaml`, together with the route
definitions in `io.sirix.rest.SirixVerticle` and the handlers under
`io.sirix.rest.crud`. Where the spec and the handlers disagree, the handlers
win and the disagreement is recorded here.

Requirements are stated as wire behaviour — the request pysirix must put on the
socket, and what it must do with the response — because that is what a client
can be wrong about. They are deliberately not statements about pysirix's
internal structure.

## 1. Query parameter names

| ID | Requirement |
|---|---|
| PY-001 | Metadata-wrapped reads send the parameter named `withMetaData`. The server reads exactly this name (`JsonGet.kt`); Vert.x query-parameter lookup is case-sensitive. |
| PY-002 | Top-level pagination sends its cursor as `startNodeKey`. The name `lastTopLevelNodeKey` must never appear on the wire: the server removed it in `cd6803efe` and now rejects it. |
| PY-003 | No `hashKind` parameter is ever sent. `hashKind` is a Java builder method name, not a REST parameter. |
| PY-004 | `useDeweyIDs` is sent only when DeweyIDs are requested, as the string `true`. |

## 2. Revision selection

| ID | Requirement |
|---|---|
| PY-010 | A single `int` revision is sent as `revision`; a single `datetime` as `revision-timestamp` in ISO-8601. |
| PY-011 | A `(int, int)` revision range is sent as `start-revision` + `end-revision`; a `(datetime, datetime)` range as `start-revision-timestamp` + `end-revision-timestamp`. |
| PY-012 | `diff()` sends `first-revision` and `second-revision` as integers only. The server parses both with `requireIntParam`, so a timestamp is a guaranteed 400; pysirix raises `ValueError` client-side instead of issuing the doomed request. |
| PY-013 | `diff()` rejects `first_revision >= second_revision` client-side with `ValueError`. The server requires `1 <= first-revision < second-revision`. |
| PY-014 | `history()` supports the server's two mutually exclusive pagination forms — `revisions=N`, or `startRevision`+`endRevision` — and rejects a partial or mixed combination with `ValueError`. |

## 3. Presence-valued parameters

The server treats some parameters as "present or absent", not "true or false".

| ID | Requirement |
|---|---|
| PY-020 | `prettyPrint` is sent only when pretty printing is requested, and is never sent with the value `false`. Per the spec, *any* value — including the empty string — enables it, so `prettyPrint=false` would enable pretty printing. |
| PY-021 | A falsy-but-meaningful parameter value is never dropped. In particular `startResultSeqIndex=0` is sent, and `endResultSeqIndex=0` is sent: 0 is a valid 0-based index, and the server's window is inclusive. |

## 4. Optimistic concurrency

| ID | Requirement |
|---|---|
| PY-030 | When a node hash is available, updates and deletes send it in the standard `If-Match` request header. The server prefers `If-Match` and keeps the request-`ETag` form only as a documented legacy fallback. |
| PY-031 | When no hash is available (`hashType=NONE` resources: no `ETag` response header, or an empty one), `get_etag()` returns `None` and the update/delete request carries neither `If-Match` nor `ETag`. |
| PY-032 | A hash supplied by the caller or read from an `ETag` response header is forwarded verbatim, RFC-7232 quotes included; the server strips them itself. |

## 5. Resource creation

| ID | Requirement |
|---|---|
| PY-040 | `hashType` is always sent, and defaults to `NONE`, matching the server default. Explicit values reach the server unchanged, including removed kinds such as `POSTORDER`; any server rejection propagates as `SirixServerError`. See [Node hashes](README.md#node-hashes) for supported kinds and server compatibility. |
| PY-041 | `commitMessage` and `commitTimestamp` are forwarded on resource creation when given. |
| PY-042 | `Database.create_resources()` uploads serialized documents with `POST /{database}` using `multipart/form-data`. Each filename names a resource; every part uses the database type's media type. `hashType` defaults to `NONE`; `useDeweyIDs` is sent only when enabled. The server creates a missing database, imports files in order, and preserves earlier successful imports if a later file fails. |

## 6. Updates

| ID | Requirement |
|---|---|
| PY-050 | A JSON update always sends `insert`, one of `asFirstChild`, `asLeftSibling`, `asRightSibling`. The server requires it (`"Insertion mode must be given."`) and its JSON insertion-mode enum has no `replace` member. |
| PY-051 | `Insert.REPLACE` on a JSON resource raises `ValueError` client-side. `JsonInsertionMode.valueOf("REPLACE")` is a 400; `replace` is XML-only. |
| PY-052 | `commitMessage` and `commitTimestamp` are forwarded on updates when given. |

## 7. Reads

| ID | Requirement |
|---|---|
| PY-060 | `nodeId`, `maxLevel`, `nextTopLevelNodes`, `startNodeKey`, `numberOfNodes` and `maxChildren` are sent under exactly those names, and only when requested. |
| PY-061 | Reads send an `Accept` header matching the database type, so the server selects the JSON or XML pipeline. `HEAD` requires it: both head routes are registered with `produces`. |
| PY-062 | A read returns the server's body unchanged, and pysirix never guesses which of two shapes a paginated page used. Page one of a paginated read (`nextTopLevelNodes`, no cursor or cursor 0) is the bare top-level records; a page with a non-zero cursor wraps them as `{"value": [...]}`. Body inspection cannot separate the two -- a root object with a member named `value` produces a page one shaped exactly like the envelope -- so `unwrap_paginated_records(body, cursor)` resolves it from the cursor that was *sent*. Metadata reads are uniform across pages and need no unwrapping. |

## 8. Queries

| ID | Requirement |
|---|---|
| PY-070 | A server-wide query posts a JSON body to `/` with the field `query`; `startResultSeqIndex`, `endResultSeqIndex`, `commitMessage`, `commitTimestamp`, `plan` and `planStage` are included when given. |
| PY-071 | `plan` is sent as a JSON boolean in the POST body, and `planStage` as one of `parsed`, `optimized`, `both`, `candidates`; an unknown stage raises `ValueError` client-side. |
| PY-072 | A resource-scoped query is a GET on `/{database}/{resource}` carrying `query`, so it is a read (`view`) rather than the `POST` update route. |

## 9. Endpoint coverage

| ID | Requirement |
|---|---|
| PY-080 | `GET /health` is reachable without authentication and returns the server's status object. |
| PY-081 | `GET /metrics` is reachable without authentication and returns the Prometheus text exposition. |
| PY-082 | `GET /openapi.yaml` is reachable without authentication and returns the served specification as text. |
| PY-083 | `GET /{database}/{resource}/pathSummary` is exposed, with the optional `revision` parameter. |
| PY-084 | `POST /logout` is **not exposed**. It cannot succeed with the payload its own specification documents: it decodes the body with Vert.x `UserConverter`, which wants a serialized `User` (`{"principal": ..., "attributes": ...}`) rather than the bare principal `POST /token` returns, and it then asks `OAuth2Auth.revoke` for the token types `access-token`/`refresh-token`, looking them up under those exact keys in a principal that spells them `access_token`/`refresh_token` -- so it fails `"Cannot revoke null token"` even once the body is reshaped. `Sirix.dispose()` stops the local refresh; revoking server-side waits on the server fix. |
| PY-085 | `Resource.revert()` posts JSON to `/{database}/{resource}/revert` with required `targetRevision` and optional `expectedHead` and `message`. It returns `revision` and `previousHead`. Restoration appends a revision for JSON and XML, preserves older revisions, and rejects a stale expected head with 409 without committing. No node hash precondition or query parameters are sent. |

## 10. Authentication

| ID | Requirement |
|---|---|
| PY-090 | Every field of the token response except `access_token` is optional. A server started with `auth.mode=none` returns a principal without `expires_in`, `refresh_token` or `token_type`; pysirix must authenticate against it rather than raise. A response missing `access_token` fails authentication, including refresh responses. |
| PY-091 | No refresh is scheduled without a usable positive `expires_in` and a refresh token. Every positive lifetime with a refresh token schedules renewal before expiry, including lifetimes within the refresh leeway. |
| PY-092 | A missing `token_type` defaults to `Bearer` in the `Authorization` header. |
| PY-093 | A refresh is only attempted when a `refresh_token` was issued. |
| PY-094 | `dispose()` is safe to call whether or not a refresh was ever scheduled. |

## 11. Response shapes

| ID | Requirement |
|---|---|
| PY-100 | `Metadata.hash` is a `str`. The server serializes the node hash as a string because it does not fit in a double. |
| PY-101 | `NodeType` covers every kind the 1.0 serializer emits, including the fused object-member kinds `OBJECT_NAMED_OBJECT`, `OBJECT_NAMED_ARRAY`, `OBJECT_NAMED_STRING`, `OBJECT_NAMED_NUMBER`, `OBJECT_NAMED_BOOLEAN` and `OBJECT_NAMED_NULL`. |
| PY-102 | `PathSummaryNode` describes a path-summary entry: `nodeKey`, `path`, `references`, `level`. |

## 12. Errors

| ID | Requirement |
|---|---|
| PY-110 | Any non-2xx response raises `SirixServerError` carrying the server's `{"statusCode", "message"}` body text. |
| PY-111 | `resource_exists()` maps 200 to `True` and 404 to `False`, and raises for anything else rather than reporting a 5xx as "does not exist". |

## 13. The JsonStore layer

`JsonStore` is pysirix's own abstraction -- there is no store on the server -- so
its requirements are about the requests and queries it builds.

| ID | Requirement |
|---|---|
| PY-120 | `find_by_key(None)` reads the whole store and sends no `nodeId`. httpx renders `None` as an empty value, so a `None` node key would go out as `nodeId=`; the server reads that as "no node key" only because it parses the value with `toLongOrNull`, and a stricter parse would make it a 400. |
| PY-121 | Every JSONiq query a store method builds binds the variables it goes on to use. |

## 14. Endpoint request shapes

The method, path and headers of each endpoint, from the route table. These are
the requirements mutation testing showed the suite was not pinning: a mutant that
renamed `Content-Type` to nonsense, or sent `DELETE` to the wrong path, survived
because only the parameters were ever asserted.

| ID | Requirement |
|---|---|
| PY-130 | Creating a database is `PUT /{database}` with `Content-Type` set to the database type's media type. |
| PY-131 | Database info is `GET /{database}` with `Accept: application/json`; deleting one is `DELETE /{database}`; deleting everything is `DELETE /`. |
| PY-132 | Server info is `GET /` and sends `withResources=true` unless resources are explicitly not wanted. |
| PY-133 | Resource existence is `HEAD /{database}/{resource}` with the database type's media type in `Accept`; 200 is `True`, 404 is `False`, anything else raises. |
| PY-134 | Deleting a resource is `DELETE /{database}/{resource}`, and sends `nodeId` only when a node is named -- including node 0. |
| PY-135 | The token request body is `{"username", "password", "grant_type": "password"}`. |
| PY-136 | Token field names are normalised from `-` to `_`, so a server that hyphenates them is understood. |
| PY-137 | A scheduled refresh fires `REFRESH_LEEWAY_SECONDS` before expiry, or halfway through a positive lifetime at or below that leeway. Synchronous timers run on daemon threads so they cannot hold the interpreter open at exit. |
| PY-138 | Resource reads send `Accept` matching the database type. `history` and `pathSummary` always send `Accept: application/json`, for both JSON and XML resources. |
| PY-139 | An update sends `Content-Type` matching the database type, `nodeId`, and `insert`; a delete sends `Content-Type` too. When no precondition was supplied, the hash is fetched for the node being changed, not another. |
| PY-140 | A revision range is two revision numbers or two timestamps; one of each raises `ValueError`. The server has a separate parameter pair for each kind and no way to express a mixed range. |
| PY-141 | An update serializes its payload the same way a create does: a `str` is sent as given, a JSON document is `json.dumps`-ed, an XML element is `ET.tostring`-ed. |

## Server follow-ups

- `sirix-rest-xml-update-commit-metadata`: the pinned server accepts XML updates
  but discards their `commitMessage` and `commitTimestamp`, retaining the creation
  message and using the current time. The SDK continues forwarding both fields.
  `test_py052_update_commit_metadata_persists` checks their persistence through
  history for both clients; only XML is a strict expected failure. A server fix
  produces an unexpected pass that fails CI until the marker is removed. JSON
  remains a required passing check.
