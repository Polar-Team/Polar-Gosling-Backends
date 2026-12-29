"""Regression test: the ``ydb`` service pins ``platform: linux/amd64``.

Stable ``ydbplatform/local-ydb`` tags (e.g. ``25.4.1``, the CI pin) are
published for ``linux/amd64`` only; upstream multi-arch publishing currently
covers only the floating ``nightly``/``trunk`` tags, which this stack must
not use (see ``scripts/check_compose.py``). Without an explicit platform,
Docker on Apple Silicon warns:

    WARNING: The requested image's platform (linux/amd64) does not match
    the detected host platform (linux/arm64/v8.x) and no specific platform
    was requested

Pinning ``platform: linux/amd64`` in ``docker-compose.yml`` makes the
emulation (Rosetta 2 / OrbStack / QEMU) intentional and silences the
warning; on ``linux/amd64`` hosts (CI) it is a no-op. Drop the pin (and this
test) once a pinned stable tag ships a multi-arch index.
"""

from __future__ import annotations

from pathlib import Path

import yaml


def test_ydb_service_pins_amd64_platform(compose_file: Path) -> None:
    """The raw compose file declares ``platform: linux/amd64`` for ``ydb``."""
    raw = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
    ydb = raw["services"]["ydb"]
    assert ydb["image"].startswith("ydbplatform/local-ydb:")
    assert ydb.get("platform") == "linux/amd64", (
        "ydb service must pin `platform: linux/amd64`: stable local-ydb "
        "tags are amd64-only, so ARM64 hosts need explicit emulation "
        f"(got platform={ydb.get('platform')!r})"
    )

    # Emulated `ydbd` peaks at ~2.4GiB (measured cgroup memory.peak on
    # ARM64/OrbStack) and Compose sets swap == memory, so the previous 1g
    # limit OOM-killed it (exit -9) into a restart loop. Keep >= 3g.
    memory_limit = ydb["deploy"]["resources"]["limits"]["memory"]
    assert memory_limit == "3g", (
        f"ydb memory limit must stay at 3g for emulated amd64 on ARM64 "
        f"hosts (got {memory_limit!r})"
    )
