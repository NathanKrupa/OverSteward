# ABOUTME: MIDDLE layer — builds the environment-config patch for a new cron service, from a sibling or a repo.
# ABOUTME: Pure: takes the config Railway reported and a CronSpec, returns the patch; never talks to Railway.

"""Decide what a new cron service looks like.

Every AG cron service shares one shape — the same repo and branch as its
siblings, the same shared-variable references, ``restartPolicyType: NEVER``,
a start command and a schedule. Hand-building that in the dashboard is where
the drift comes from (a cron without ``SENTRY_DSN``, a cron pointed at the
wrong branch), so the patch is derived from a sibling that already runs and
only the parts that make this cron *this* cron are supplied.

A cron with no such sibling is built from a repo and branch instead, and
carries only the variables its spec names.

The patch touches exactly one service. It never edits the sibling, never
edits shared variables, and never carries a key it was not asked for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: A cron service runs its start command to completion and exits; Railway
#: must not restart it, or a failed run loops until the next tick.
_RESTART_NEVER = "NEVER"


class PlanError(ValueError):
    """The spec cannot be turned into a patch — a name clash, a missing sibling."""


@dataclass(frozen=True)
class CronSpec:
    """What makes the new cron service distinct: its command, schedule, variables and origin."""

    name: str
    start_command: str
    schedule: str
    variables: dict[str, str] = field(default_factory=dict)
    sealed: frozenset[str] = field(default_factory=frozenset)
    #: Exactly one origin: a sibling service to clone, or a repo and branch to build from.
    like: str | None = None
    repo: str | None = None
    branch: str | None = None

    @property
    def origin(self) -> str:
        """How the operator and the commit message name where this cron comes from."""
        if self.repo is not None:
            return f"built from {self.repo}@{self.branch}"
        return f"cloned from {self.like}"


def service_id_for(services: list[dict[str, Any]], name: str) -> str:
    """The id of the service called ``name`` in a ``railway service list`` reading."""
    for service in services:
        if service.get("name") == name:
            return str(service["id"])
    raise PlanError(f"no service named {name!r} in this project")


def adoptable_service_id(config: dict[str, Any], services: list[dict[str, Any]], name: str) -> str | None:
    """The id of an existing service called ``name`` that is still empty, else None.

    A service that exists but carries no source and no start command in this
    environment is what an earlier run leaves behind when it created the
    service and then failed to commit its config. Adopting it is the recovery
    path; a service that already *runs* under that name is a clash, and stays
    one.
    """
    for service in services:
        if service.get("name") != name:
            continue
        existing = config.get("services", {}).get(str(service["id"])) or {}
        if _is_configured(existing):
            raise PlanError(f"a service named {name!r} already exists and is configured in this environment")
        return str(service["id"])
    return None


def _is_configured(service: dict[str, Any]) -> bool:
    return bool(service.get("source")) or bool(service.get("deploy", {}).get("startCommand"))


def build_patch(
    config: dict[str, Any],
    services: list[dict[str, Any]],
    spec: CronSpec,
    *,
    new_service_id: str,
) -> dict[str, Any]:
    """The environment-config patch that configures ``new_service_id``.

    ``config`` is the environment's config (the shape ``railway environment
    config --json`` prints); ``services`` is the project's service list. The
    sibling's ``source``, ``build``, ``deploy`` and ``variables`` are copied
    verbatim — variable values included, because a ``${{shared.X}}`` reference
    and a template literal are both things the new service must carry
    unchanged — then the spec's start command, schedule and variables are laid
    over them.
    """
    adoptable_service_id(config, services, spec.name)
    base = _repo_base(spec) if spec.repo is not None else _sibling_base(config, services, spec)
    missing = sorted(spec.sealed - spec.variables.keys())
    if missing:
        raise PlanError(f"sealed but not set: {', '.join(missing)}")

    deploy = dict(base.get("deploy", {}))
    deploy.update(
        startCommand=spec.start_command,
        cronSchedule=spec.schedule,
        restartPolicyType=_RESTART_NEVER,
    )
    variables: dict[str, dict[str, Any]] = {
        name: dict(value) for name, value in base.get("variables", {}).items()
    }
    for name, value in spec.variables.items():
        entry: dict[str, Any] = {"value": value}
        if name in spec.sealed:
            entry["isSealed"] = True
        variables[name] = entry

    service: dict[str, Any] = {"source": dict(base["source"])}
    if "build" in base:
        service["build"] = dict(base["build"])
    service.update(deploy=deploy, variables=variables)
    return {"services": {new_service_id: service}}


def _repo_base(spec: CronSpec) -> dict[str, Any]:
    """A cron with no sibling of its shape: its source is the repo and branch, its build comes
    from the repo's own config file, and it carries no variable it was not given — nothing is
    cloned, so no other service's secrets travel with it."""
    if spec.like is not None:
        raise PlanError("give exactly one of --like or --repo")
    if not spec.branch:
        raise PlanError("--repo needs --branch")
    owner, slash, name = spec.repo.partition("/") if spec.repo else ("", "", "")
    if not (owner and slash and name) or "/" in name:
        raise PlanError(f"--repo must be OWNER/NAME, got {spec.repo!r}")
    return {"source": {"repo": spec.repo, "branch": spec.branch}}


def _sibling_base(config: dict[str, Any], services: list[dict[str, Any]], spec: CronSpec) -> dict[str, Any]:
    """The sibling's source, build, deploy and variables, refused when any value is unreadable."""
    if spec.like is None:
        raise PlanError("give exactly one of --like or --repo")
    if spec.branch is not None:
        raise PlanError("--branch goes with --repo; a cloned cron takes its sibling's branch")
    sibling_id = service_id_for(services, spec.like)
    sibling = config.get("services", {}).get(sibling_id)
    if sibling is None:
        raise PlanError(f"sibling {spec.like!r} has no config in this environment")
    unreadable = sorted(
        name
        for name, entry in sibling.get("variables", {}).items()
        if entry.get("value") is None and name not in spec.variables
    )
    if unreadable:
        raise PlanError(
            f"sibling variable(s) with no readable value (sealed?): {', '.join(unreadable)} — "
            "supply each with --var-file or --var"
        )
    return {
        "source": sibling.get("source", {}),
        "build": sibling.get("build", {}),
        "deploy": sibling.get("deploy", {}),
        "variables": sibling.get("variables", {}),
    }
