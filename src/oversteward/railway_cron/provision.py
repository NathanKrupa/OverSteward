# ABOUTME: MIDDLE layer — orchestrates one cron-service provisioning: read, plan, preview, create, commit, verify.
# ABOUTME: Railway calls are injected so the sequence is testable; a dry run touches nothing.

"""Provision a cron service, or show what provisioning would do.

The sequence is: read the project's services and environments, read the
target environment's config, build the patch from a sibling or a repo, print the
redacted preview, and — only with ``apply`` — create the service, commit the
patch, then **re-read the config and check the service carries the schedule
and every variable name, from the source that was committed**. A commit that answered is not the proof; the
read-back is.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from oversteward.railway_cron import client
from oversteward.railway_cron.plan import CronSpec, PlanError, adoptable_service_id, build_patch
from oversteward.railway_cron.render import render_preview

#: A placeholder id for the dry run's preview — no service exists yet.
_PLANNED_ID = "<new>"


class VerifyError(RuntimeError):
    """The commit answered, but the re-read config does not show what was asked for."""


@dataclass(frozen=True)
class RailwayCalls:
    """The Railway operations the sequence needs, so a test can hand in fakes."""

    read_project: Callable[[str], tuple[list[dict[str, Any]], list[dict[str, Any]]]] = client.read_project
    read_config: Callable[[str], dict[str, Any]] = client.read_environment_config
    create_service: Callable[[str, str], str] = client.create_service
    apply_patch: Callable[..., None] = client.apply_patch
    sleep: Callable[[float], None] = time.sleep


def provision(
    spec: CronSpec,
    *,
    project_id: str,
    environment: str,
    apply: bool,
    calls: RailwayCalls | None = None,
) -> str:
    """Plan (and with ``apply``, create and commit) the cron service; return the preview."""
    calls = calls or RailwayCalls()
    services, environments = calls.read_project(project_id)
    environment_id = _environment_id(environments, environment)
    config = calls.read_config(environment_id)
    planned = build_patch(config, services, spec, new_service_id=_PLANNED_ID)
    preview = render_preview(planned, _PLANNED_ID, spec)
    if not apply:
        return f"{preview}\n\n(dry run — nothing created; pass --apply to provision)"

    adopted = adoptable_service_id(config, services, spec.name)
    service_id = adopted or calls.create_service(project_id, spec.name)
    patch = {"services": {service_id: planned["services"][_PLANNED_ID]}}
    calls.apply_patch(environment_id, patch, message=f"provision cron {spec.name} ({spec.origin})")
    _verify_settled(calls, environment_id, service_id, patch)
    how = "adopted empty service" if adopted else "service"
    return f"{preview}\n\napplied: {how} {spec.name} = {service_id} in {environment}"


def _environment_id(environments: list[dict[str, Any]], name: str) -> str:
    for environment in environments:
        if environment.get("name") == name:
            return str(environment["id"])
    raise PlanError(f"no environment named {name!r} in this project")


#: The deploy keys the read-back must show exactly as committed — the two the
#: spec sets and the one the plan forces.
_VERIFIED_DEPLOY_KEYS = ("startCommand", "cronSchedule", "restartPolicyType")

#: Where the cron's code comes from — for a repo cron, the one input no read
#: before the commit can check (Railway's token cannot see its GitHub app).
_VERIFIED_SOURCE_KEYS = ("repo", "branch")


#: Railway answers the commit before it has attached a repo source, so the
#: first read-back can show the service without it (measured 2026-12-14: the
#: source appeared a few seconds later). Re-read for up to ~30 s before calling
#: a mismatch; a read-back that never matches is still refused.
_READ_BACK_ATTEMPTS = 6
_READ_BACK_PAUSE_SECONDS = 5.0


def _verify_settled(calls: RailwayCalls, environment_id: str, service_id: str, patch: dict[str, Any]) -> None:
    for attempt in range(_READ_BACK_ATTEMPTS):
        try:
            _verify(calls.read_config(environment_id), service_id, patch)
            return
        except VerifyError:
            if attempt == _READ_BACK_ATTEMPTS - 1:
                raise
            calls.sleep(_READ_BACK_PAUSE_SECONDS)


def _verify(config: dict[str, Any], service_id: str, patch: dict[str, Any]) -> None:
    """Refuse to report success unless the re-read config shows what was committed.

    Checked against the *committed patch*, not the spec: the cloned variables
    are the ones this tool exists to get right, and a read-back that looked
    only at the two the operator typed would certify a cron missing its
    ``SENTRY_DSN``.
    """
    service = config.get("services", {}).get(service_id)
    if service is None:
        raise VerifyError(f"service {service_id} is absent from the re-read config")
    committed = patch["services"][service_id]
    for key in _VERIFIED_DEPLOY_KEYS:
        got = service.get("deploy", {}).get(key)
        if got != committed["deploy"].get(key):
            raise VerifyError(f"re-read deploy.{key} is {got!r}, expected {committed['deploy'].get(key)!r}")
    got_source = service.get("source") or {}
    for key in _VERIFIED_SOURCE_KEYS:
        if got_source.get(key) != committed["source"].get(key):
            expected = committed["source"].get(key)
            raise VerifyError(f"re-read source.{key} is {got_source.get(key)!r}, expected {expected!r}")
    missing = sorted(committed["variables"].keys() - service.get("variables", {}).keys())
    if missing:
        raise VerifyError(f"re-read config lacks variables: {', '.join(missing)}")


__all__ = ["CronSpec", "PlanError", "RailwayCalls", "VerifyError", "provision"]
