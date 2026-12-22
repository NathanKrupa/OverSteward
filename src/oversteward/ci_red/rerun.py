# ABOUTME: MIDDLE service for `ci_red.py rerun` — re-dispatches a ci-red issue's workflow on the
# ABOUTME: one commit its closing verdict would accept, through a temporary branch it then deletes.

"""Re-run a ci-red issue's CI after GitHub orphaned the run that would have cleared it (OS#702).

**Not the first thing to try.** While the red run still exists and nothing was
wrong at its commit, ``gh run rerun <run> --failed`` runs only its failed jobs,
under the event that started it, and ``ci_red.py record <key> green --ref <run>``
accepts the result. ``rerun`` is for a red run GitHub has lost.

``green`` and ``fixed-in-place`` close an issue only on a successful run of the
red run's workflow at one particular commit. When GitHub loses that run, this
produces a fresh one there, and nothing more: it closes nothing, and the caller
records the verdict with ``ci_red.py record`` once the run is green.

**Which commit.** The red PR's merge head when the PR merged at a commit it
lists after the one the issue reports testing — the commit ``fixed-in-place``
accepts. Otherwise (the PR is unmerged, merged at the tested commit itself, or
the issue names no PR) the tested commit, which ``green`` accepts.

**Which jobs.** A dispatch is another event, so it can start a job whose ``if:``
kept it out of the red run, and ``green`` waits for the whole run. On 2026-11-20
one such job, about four hours long, held a line shut (OS#770). So the red run's
skipped jobs are read first, and each is a refusal without ``allow_skipped``.
One exception: where the workflow, at the commit dispatched, declares a boolean
input ``skip_<job>``, the dispatch passes ``true`` for it and that job stays out.

**How.** A workflow is dispatched on a branch, so ``ci-verify-<n>`` is created
at that commit and the workflow is dispatched on it. Once the new run is seen,
the branch is deleted, but only while it still points at that commit: a branch
someone has moved is left where it is and reported. A branch already gone is
done.

Everything that can refuse is checked before anything is written: the issue
must be one the last sweep saw and still open, it must report its tested commit
and red run, the workflow at that commit must declare ``workflow_dispatch``, no
skipped job may be left for the dispatch to start (unless allowed), and
``ci-verify-<n>`` must not already exist.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import yaml

from .sources import SourceUnavailableError, Target
from .triage import (
    VERDICT_FIXED_IN_PLACE,
    VERDICT_GREEN,
    CiRedIssue,
    CiRedSource,
    CiRedUnreadable,
    VerdictError,
    VerdictStore,
    follows,
    swept_issue,
)

BRANCH_PREFIX = "ci-verify-"
#: How often, and how many seconds apart, the new run is looked for after the dispatch.
RUN_READS = 10
RUN_READ_INTERVAL = 3.0

REF_DELETED = "deleted"
REF_ALREADY_GONE = "already gone"
DISPATCH_TRIGGER = "workflow_dispatch"
CONCLUSION_SKIPPED = "skipped"
ALLOW_SKIPPED_FLAG = "--allow-skipped-jobs"


class RerunRefused(RuntimeError):
    """The rerun was refused before anything was written."""


class WorkflowSource(Protocol):
    def workflow_path(self, full_name: str, workflow_id: int) -> str: ...

    def file_at(self, full_name: str, path: str, sha: str) -> bytes: ...

    def ref_sha(self, full_name: str, branch: str) -> str | None: ...

    def create_ref(self, full_name: str, branch: str, sha: str) -> None: ...

    def delete_ref(self, full_name: str, branch: str) -> None: ...

    def dispatch(
        self, full_name: str, workflow_id: int, branch: str, inputs: Mapping[str, str]
    ) -> None: ...

    def dispatched_runs(
        self, full_name: str, workflow_id: int, branch: str
    ) -> tuple[tuple[int, str], ...]: ...


@dataclass(frozen=True)
class Rerun:
    """A dispatched run, the verdict it can support, and what became of the temporary branch."""

    key: str
    verdict: str
    sha: str
    run_id: int
    workflow_path: str
    branch: str
    #: :data:`REF_DELETED`, :data:`REF_ALREADY_GONE`, or why the branch was left in place.
    ref_outcome: str
    #: The workflow inputs the dispatch passed, each ``name=value``.
    inputs: tuple[str, ...] = ()

    @property
    def ref_left(self) -> bool:
        return self.ref_outcome not in (REF_DELETED, REF_ALREADY_GONE)


def _read[T](call: Callable[[], T]) -> T:
    try:
        return call()
    except SourceUnavailableError as exc:
        raise CiRedUnreadable(str(exc)) from exc


def verdict_commit(issue: CiRedIssue, target: Target, source: CiRedSource) -> tuple[str, str]:
    """The closing verdict a green run can support, and the commit that run must test."""
    if issue.tested_sha is None or issue.red_run is None:
        raise RerunRefused(f"{issue.key} reports no tested commit and red run to re-run")
    if issue.red_pr is None:
        return VERDICT_GREEN, issue.tested_sha
    pr = _read(lambda: source.pr_info(target.full_name, issue.red_pr))
    if pr.state != "MERGED":
        return VERDICT_GREEN, issue.tested_sha
    if pr.head_sha is None:
        raise CiRedUnreadable(f"PR #{issue.red_pr}'s merge head could not be read")
    if follows(pr.commits, issue.tested_sha, pr.head_sha):
        return VERDICT_FIXED_IN_PLACE, pr.head_sha
    return VERDICT_GREEN, issue.tested_sha


def _triggers(workflow: Any) -> Any:
    """The workflow's ``on:``, which YAML 1.1 reads as the key ``True``."""
    if not isinstance(workflow, dict):
        return None
    return workflow.get("on", workflow.get(True))


def _read_triggers(blob: bytes) -> Any:
    try:
        return _triggers(yaml.safe_load(blob))
    except yaml.YAMLError as exc:
        raise CiRedUnreadable("the workflow file is not YAML") from exc


def dispatchable(blob: bytes) -> bool:
    """Whether a workflow file declares the ``workflow_dispatch`` trigger."""
    triggers = _read_triggers(blob)
    if isinstance(triggers, str):
        return triggers == DISPATCH_TRIGGER
    if isinstance(triggers, (list, dict)):
        return DISPATCH_TRIGGER in triggers
    return False


def boolean_inputs(blob: bytes) -> frozenset[str]:
    """The boolean inputs a workflow file's ``workflow_dispatch`` trigger declares."""
    triggers = _read_triggers(blob)
    dispatch = triggers.get(DISPATCH_TRIGGER) if isinstance(triggers, dict) else None
    inputs = dispatch.get("inputs") if isinstance(dispatch, dict) else None
    if not isinstance(inputs, dict):
        return frozenset()
    return frozenset(
        str(name)
        for name, spec in inputs.items()
        if isinstance(spec, dict) and spec.get("type") == "boolean"
    )


def skip_input(job: str) -> str:
    """The input that keeps ``job`` out of a dispatch: ``neon-tests`` → ``skip_neon_tests``."""
    return "skip_" + re.sub(r"[^a-z0-9]+", "_", job.lower()).strip("_")


def _dispatch_inputs(
    source: CiRedSource, target: Target, issue: CiRedIssue, blob: bytes, allow_skipped: bool
) -> dict[str, str]:
    """The inputs that keep the red run's skipped jobs out; a job none can keep out is refused."""
    jobs = _read(lambda: source.run_jobs(target.full_name, issue.red_run))
    declared = boolean_inputs(blob)
    skipped = [job.name for job in jobs if job.conclusion == CONCLUSION_SKIPPED]
    startable = [name for name in skipped if skip_input(name) not in declared]
    if not allow_skipped and (startable or not jobs):
        found = (
            f"skipped {', '.join(startable)}, which a dispatch may run"
            if jobs
            else "lists no jobs, so which it skipped is unknown"
        )
        raise RerunRefused(
            f"{issue.key}: run {issue.red_run} {found}. If nothing was wrong at its commit, "
            f"re-run its failed jobs instead: gh run rerun {issue.red_run} --failed --repo "
            f"{target.full_name}, then ci_red.py record {issue.key} green --ref {issue.red_run}. "
            f"To dispatch anyway, add {ALLOW_SKIPPED_FLAG}"
        )
    return {skip_input(name): "true" for name in skipped if skip_input(name) in declared}


@dataclass(frozen=True)
class _Plan:
    target: Target
    issue: CiRedIssue
    verdict: str
    sha: str
    workflow_id: int
    workflow_path: str
    branch: str
    inputs: Mapping[str, str]


def _plan(
    store: VerdictStore,
    source: CiRedSource,
    workflows: WorkflowSource,
    targets: Iterable[Target],
    key: str,
    allow_skipped: bool,
) -> _Plan:
    """Everything the rerun needs, with every refusal raised before anything is written."""
    try:
        target, issue = swept_issue(store, source, targets, key)
    except VerdictError as exc:
        raise RerunRefused(str(exc)) from exc
    verdict, sha = verdict_commit(issue, target, source)
    red = _read(lambda: source.run_info(target.full_name, issue.red_run))
    path = _read(lambda: workflows.workflow_path(target.full_name, red.workflow_id))
    blob = _read(lambda: workflows.file_at(target.full_name, path, sha))
    if not dispatchable(blob):
        raise RerunRefused(
            f"{target.id}: {path} at {sha} has no {DISPATCH_TRIGGER} trigger, so it cannot be "
            "dispatched"
        )
    inputs = _dispatch_inputs(source, target, issue, blob, allow_skipped)
    branch = f"{BRANCH_PREFIX}{issue.number}"
    existing = _read(lambda: workflows.ref_sha(target.full_name, branch))
    if existing is not None:
        raise RerunRefused(
            f"{target.id}: branch {branch} already exists at {existing}; left in place"
        )
    return _Plan(target, issue, verdict, sha, red.workflow_id, path, branch, inputs)


def _settle_ref(workflows: WorkflowSource, plan: _Plan) -> str:
    """Delete the temporary branch only while it still holds the dispatched commit."""
    full_name = plan.target.full_name
    now = _read(lambda: workflows.ref_sha(full_name, plan.branch))
    if now is None:
        return REF_ALREADY_GONE
    if now != plan.sha:
        return f"moved to {now}"
    _read(lambda: workflows.delete_ref(full_name, plan.branch))
    return REF_DELETED


def _settle_or_report(workflows: WorkflowSource, plan: _Plan) -> str:
    """:func:`_settle_ref`, with a branch that could not be read reported as left in place."""
    try:
        return _settle_ref(workflows, plan)
    except CiRedUnreadable as exc:
        return f"could not be checked — {exc}"


def _new_run(
    workflows: WorkflowSource, plan: _Plan, before: set[int], sleep: Callable[[float], None]
) -> int | None:
    for _ in range(RUN_READS):
        sleep(RUN_READ_INTERVAL)
        try:
            runs = workflows.dispatched_runs(plan.target.full_name, plan.workflow_id, plan.branch)
        except SourceUnavailableError as exc:
            raise CiRedUnreadable(
                f"dispatched, but the runs on {plan.branch} could not be read — {exc}; "
                f"{plan.branch} left in place"
            ) from exc
        fresh = [run_id for run_id, head in runs if run_id not in before and head == plan.sha]
        if fresh:
            return max(fresh)
    return None


def _dispatch(workflows: WorkflowSource, plan: _Plan) -> None:
    """Dispatch the workflow; on failure take the branch back down and report what is left."""
    full_name = plan.target.full_name
    try:
        workflows.dispatch(full_name, plan.workflow_id, plan.branch, plan.inputs)
    except SourceUnavailableError as exc:
        outcome = _settle_or_report(workflows, plan)
        left = "" if outcome in (REF_DELETED, REF_ALREADY_GONE) else (
            f"; {plan.branch} {outcome}, left in place"
        )
        raise CiRedUnreadable(f"the dispatch failed — {exc}{left}") from exc


def rerun(
    store: VerdictStore,
    source: CiRedSource,
    workflows: WorkflowSource,
    targets: Iterable[Target],
    key: str,
    *,
    sleep: Callable[[float], None],
    allow_skipped: bool = False,
) -> Rerun:
    """Dispatch the issue's workflow on the commit its verdict needs, then clear the branch."""
    plan = _plan(store, source, workflows, targets, key, allow_skipped)
    full_name = plan.target.full_name
    before = {
        run_id
        for run_id, _ in _read(
            lambda: workflows.dispatched_runs(full_name, plan.workflow_id, plan.branch)
        )
    }
    _read(lambda: workflows.create_ref(full_name, plan.branch, plan.sha))
    _dispatch(workflows, plan)
    run_id = _new_run(workflows, plan, before, sleep)
    if run_id is None:
        raise CiRedUnreadable(
            f"dispatched, but no run of {plan.workflow_path} on {plan.branch} at {plan.sha} "
            f"appeared after {RUN_READS} reads; {plan.branch} left in place"
        )
    outcome = _settle_or_report(workflows, plan)
    return Rerun(
        plan.issue.key,
        plan.verdict,
        plan.sha,
        run_id,
        plan.workflow_path,
        plan.branch,
        outcome,
        tuple(f"{name}={value}" for name, value in sorted(plan.inputs.items())),
    )
