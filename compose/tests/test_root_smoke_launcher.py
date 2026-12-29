"""Regression test: ``uv run python scripts/smoke_test.py`` works from the repo root.

The canonical smoke test lives at ``compose/scripts/smoke_test.py`` (it
needs the compose uv project's deps). Running the same relative command
from the repository root used to fail immediately with
``[Errno 2] No such file or directory`` because no ``scripts/`` directory
existed at the root — the smoke test "did not even start".

``scripts/smoke_test.py`` at the root is a stdlib-only launcher that
delegates to the canonical script via ``uv run --project compose``,
forwarding args/env/exit code. The canonical script and the
``make compose-smoke`` path are unchanged.
"""

from __future__ import annotations

from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parent.parent.parent
LAUNCHER: Path = REPO_ROOT / "scripts" / "smoke_test.py"
CANONICAL: Path = REPO_ROOT / "compose" / "scripts" / "smoke_test.py"


def test_root_launcher_exists_and_delegates_to_canonical_script() -> None:
    """The root launcher delegates to compose/scripts/smoke_test.py via uv."""
    assert CANONICAL.is_file(), f"canonical smoke test missing at {CANONICAL}"
    assert LAUNCHER.is_file(), (
        "repo-root scripts/smoke_test.py launcher missing; "
        "`uv run python scripts/smoke_test.py` from the root must work"
    )

    source = LAUNCHER.read_text(encoding="utf-8")
    assert 'compose" / "scripts" / "smoke_test.py"' in source or (
        '"compose"' in source and '"smoke_test.py"' in source
    ), "launcher must reference the canonical compose/scripts/smoke_test.py"
    assert '"--project"' in source and "compose" in source, (
        "launcher must delegate via `uv run --project <compose>` so the "
        "canonical script runs with the compose venv's dependencies"
    )
    # The launcher must stay stdlib-only so it also works under a bare
    # interpreter (no httpx/dotenv/ydb imports at the root).
    for forbidden in ("import httpx", "import dotenv", "import ydb"):
        assert forbidden not in source, (
            f"launcher must not import {forbidden!r} directly; it delegates "
            "to the compose uv environment instead"
        )
