"""Regression test: ``seed`` must not be profile-gated.

``mothergoose-api``, ``mothergoose-worker`` and ``uglyfox-worker`` all
``depends_on`` the one-shot ``seed`` service. When ``seed`` carried
``profiles: [seed]``, a plain ``docker compose up`` / ``docker compose
config`` (no profiles active) was invalid:

    service "mothergoose-api" depends on undefined service "seed":
    invalid compose project

Seed is idempotent and ``restart: "no"``, so it belongs to the default
(happy-path) set. Only ``trigger-emulator`` (which nothing depends on)
stays behind the ``with-triggers`` profile.
"""

from __future__ import annotations

from pathlib import Path

import yaml

# Default (non-profiled) services that must never depend on a
# profile-gated service, or plain `docker compose up` becomes invalid.
_SEED_DEPENDENTS = ("mothergoose-api", "mothergoose-worker", "uglyfox-worker")


def _load_services(compose_file: Path) -> dict:
    raw = yaml.safe_load(compose_file.read_text(encoding="utf-8"))
    return raw["services"]


def test_seed_has_no_profiles(compose_file: Path) -> None:
    """The raw compose file leaves ``seed`` in the default profile set."""
    services = _load_services(compose_file)
    assert not services["seed"].get("profiles"), (
        "seed must not be profile-gated: mothergoose-api/-worker and "
        "uglyfox-worker depends_on it, so gating it breaks plain "
        "`docker compose up` with 'depends on undefined service \"seed\"'"
    )


def test_default_services_never_depend_on_profiled_services(compose_file: Path) -> None:
    """No default service depends_on a profile-gated service.

    Generalises the seed regression: for every service without profiles,
    each ``depends_on`` target must itself have no profiles (otherwise the
    target is undefined whenever no profile is active).
    """
    services = _load_services(compose_file)
    profiled = {name for name, svc in services.items() if svc.get("profiles")}
    # Only trigger-emulator may remain profile-gated in this stack.
    assert profiled == {"trigger-emulator"}, (
        f"expected only trigger-emulator to be profile-gated, got {sorted(profiled)}"
    )

    for dependent in _SEED_DEPENDENTS:
        deps = services[dependent].get("depends_on") or {}
        assert "seed" in deps, f"{dependent} must depends_on seed (completed successfully)"
        assert deps["seed"].get("condition") == "service_completed_successfully"

    for name, svc in services.items():
        if svc.get("profiles"):
            continue  # profiled services may depend on anything
        for dep in (svc.get("depends_on") or {}):
            assert dep not in profiled, (
                f"default service {name!r} depends_on profile-gated "
                f"service {dep!r}; plain `docker compose up` would fail "
                f"with 'depends on undefined service {dep!r}'"
            )
