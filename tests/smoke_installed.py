"""
Smoke test for the built distribution, not for the working tree.

Run after installing the wheel into an environment that does *not* contain this
repository on its path: it imports pysirix the way a `pip install pysirix` user
does and exercises one full round trip against a real server. It catches what the
unit suite cannot -- a module left out of the package, an entry point that does
not resolve, a dependency declared nowhere.

    python -m build
    pip install dist/pysirix-*.whl
    python tests/smoke_installed.py            # needs a server on :9443

Exits non-zero with a one-line reason on the first failure.
"""
import os
import pathlib
import subprocess
import sys
import uuid

BASE_URL = os.environ.get("SIRIX_TEST_URL", "http://localhost:9443")


def main() -> int:
    import httpx

    import pysirix
    from pysirix import DBType, Insert, MetadataType

    installed = pathlib.Path(pysirix.__file__).resolve()
    repo = pathlib.Path(__file__).resolve().parent.parent
    if repo in installed.parents:
        return fail(
            f"imported the working tree ({installed}), not an installed package; "
            "run this from a directory outside the repository, or in an "
            "environment where the repository is not on sys.path"
        )
    print(f"pysirix {pysirix.__version__} from {installed}")

    # Every name a user is told to import must survive packaging.
    for name in (
        "sirix_sync",
        "sirix_async",
        "DBType",
        "Insert",
        "InsertPosition",
        "MetadataType",
        "NodeType",
        "PlanStage",
        "DataType",
        "TimeAxisShift",
        "SirixServerError",
        "unwrap_paginated_records",
        "include_response_text_in_errors",
    ):
        if not hasattr(pysirix, name):
            return fail(f"pysirix.{name} is missing from the installed package")

    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        sirix = pysirix.sirix_sync("admin", "admin", client)
        health = sirix.health()
        print(f"health: {health}")

        name = f"smoke-{uuid.uuid4().hex[:8]}"
        db = sirix.database(name, DBType.JSON)
        db.create()
        try:
            res = db.resource("res")
            res.create([{"n": 1}, {"n": 2}], commit_message="smoke: create")
            if res.read(None) != [{"n": 1}, {"n": 2}]:
                return fail("the resource did not read back what was written")

            # Pagination: the parameter rename that motivated 1.0.
            first = res.read(None, top_level_limit=1)
            keyed = res.read_with_metadata(
                None, top_level_limit=1, meta_type=MetadataType.KEY
            )
            cursor = keyed["value"][-1]["metadata"]["nodeKey"]
            second = pysirix.unwrap_paginated_records(
                res.read(None, top_level_limit=1, top_level_skip_last_node=cursor), cursor
            )
            if first == second or second != [{"n": 2}]:
                return fail(f"pagination did not advance: {first} then {second}")

            res.update(2, {"n": 0}, insert=Insert.LEFT, commit_message="smoke: update")
            messages = [commit.get("commitMessage") for commit in res.history()]
            if "smoke: update" not in messages:
                return fail(f"the commit message was not recorded: {messages}")

            summary = res.path_summary()
            if not summary:
                return fail("the path summary came back empty")

            # A query the shape of the resource cannot invalidate: the number of
            # top-level records, whatever they are by now.
            result = sirix.query(f"jn:size(jn:doc('{name}','res'))")
            print(f"query: {result}")
            if "3" not in str(result):
                return fail(f"the query engine did not see three records: {result}")

            if res.revert(1, expected_head=2, message="smoke: restore") != {
                "revision": 3, "previousHead": 2
            }:
                return fail("revert did not append the expected revision")
            if res.read(None) != [{"n": 1}, {"n": 2}]:
                return fail("revert did not restore the original content")

            db.create_resources({"bulk": "[1, 2]"})
            if db.resource("bulk").read(None) != [1, 2]:
                return fail("multipart creation did not import the document")
        finally:
            db.delete()

    # The console script the package declares has to resolve.
    entry = _check_console_entrypoint(installed)
    if entry.returncode != 0:
        return fail(f"the pysirix console script does not resolve: {entry.stderr.strip()}")

    print("smoke test passed")
    return 0


def _check_console_entrypoint(installed: pathlib.Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "from importlib.metadata import distribution; "
            "entry, = (ep for ep in distribution('pysirix').entry_points "
            "if ep.group == 'console_scripts' and ep.name == 'pysirix'); "
            "assert callable(entry.load())",
        ],
        cwd=installed.parent,
        capture_output=True,
        text=True,
    )


def fail(message: str) -> int:
    print(f"SMOKE FAILURE: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
