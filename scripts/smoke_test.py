#!/usr/bin/env python3
"""Repo-root launcher for the Cloud_Stack smoke test.

The canonical implementation lives at ``compose/scripts/smoke_test.py``
(it needs the ``compose`` uv project's dependencies: httpx, python-dotenv,
ydb — and a running Cloud_Stack). Running

    uv run python scripts/smoke_test.py

from the repository root used to fail immediately with
``[Errno 2] No such file or directory`` because there is no ``scripts/``
directory at the root. This stdlib-only shim delegates to the canonical
script inside the compose uv environment, forwarding arguments, the
environment (``SMOKE_TEST_VERBOSE``, ``SMOKE_TEST_TRIGGERS``, …) and the
exit code, so the command above — and plain
``python3 scripts/smoke_test.py`` — work from the repo root too.

From ``compose/`` keep using the canonical script directly:
``uv run python scripts/smoke_test.py`` (same as ``make compose-smoke``).
"""

from __future__ import annotations

import runpy
import shutil
import subprocess
import sys
from pathlib import Path


def _canonical_script(repo_root: Path) -> Path:
    return repo_root / "compose" / "scripts" / "smoke_test.py"


def main() -> None:
    """Delegate to ``compose/scripts/smoke_test.py`` in the compose venv."""
    repo_root = Path(__file__).resolve().parent.parent
    compose_dir = repo_root / "compose"
    script = _canonical_script(repo_root)

    if not script.is_file():
        print(f"ERROR: canonical smoke test not found at {script}", file=sys.stderr)
        sys.exit(2)

    uv = shutil.which("uv")
    if uv is None:
        # No uv on PATH: fall back to running the canonical script with the
        # current interpreter (works if its deps happen to be installed).
        sys.argv = [str(script), *sys.argv[1:]]
        runpy.run_path(str(script), run_name="__main__")
        return

    result = subprocess.run(
        [uv, "run", "--project", str(compose_dir), "python", str(script), *sys.argv[1:]],
        cwd=str(compose_dir),
        check=False,
    )
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
