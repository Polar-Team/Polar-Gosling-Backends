"""Regression test: the ``localstack`` healthcheck must not rely on ``curl``.

Current ``localstack/localstack`` slim images ship neither ``curl`` nor
``wget``. A curl-based probe therefore fails forever with
``exec: "curl": executable file not found in $PATH``, the container stays
``unhealthy``, and every ``service_healthy`` dependent (seed,
mothergoose-*, uglyfox-worker) never starts — even though LocalStack
itself is up (``Ready.``) and its ``/_localstack/health`` endpoint works.

LocalStack is a Python application, so ``python3`` is present in both the
pinned CI image (3.8.1) and current releases; the probe uses it instead.
"""

from __future__ import annotations

from pathlib import Path

import yaml


def test_localstack_healthcheck_uses_python3_not_curl(compose_file: Path) -> None:
    """The raw compose file probes LocalStack health via python3, not curl."""
    raw = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
    localstack = raw["services"]["localstack"]

    # The banner "Docker not available" refers to the unmounted docker
    # socket, which only Lambda execution needs. This stack runs
    # s3/sqs/events/secretsmanager only, so lambda must stay out of
    # SERVICES — if it is ever added, mount /var/run/docker.sock too.
    services_env = localstack["environment"]["SERVICES"]
    assert "lambda" not in services_env, (
        f"localstack SERVICES={services_env!r} must not include lambda "
        "without mounting the host docker socket"
    )

    test_cmd = localstack["healthcheck"]["test"]
    assert test_cmd[0] == "CMD"
    assert "curl" not in test_cmd, (
        f"localstack healthcheck must not use curl (absent from current "
        f"images); got {test_cmd!r}"
    )
    assert test_cmd[1] == "python3" and test_cmd[2] == "-c", (
        f"localstack healthcheck must run `python3 -c ...`; got {test_cmd!r}"
    )
    assert "/_localstack/health" in test_cmd[3]
