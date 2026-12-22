# ABOUTME: Reads one GitHub workflow file's text — whether a dispatch can start it, which boolean
# ABOUTME: inputs it declares, and which of its jobs no dispatch can ever start.

"""What a workflow file says about ``workflow_dispatch``, for ``ci_red.py rerun``."""

from __future__ import annotations

import re
from typing import Any

import yaml

from .triage import CiRedUnreadable

DISPATCH_TRIGGER = "workflow_dispatch"

#: A quoted string, a parenthesis, an operator, or any other single character.
_TOKEN = re.compile(r"'(?:[^']|'')*'|&&|\|\||.", re.DOTALL)
_ONE_EVENT = re.compile(r"github\.event_name\s*==\s*'([^']*)'")


def _workflow(blob: bytes) -> dict[Any, Any]:
    try:
        workflow = yaml.safe_load(blob)
    except yaml.YAMLError as exc:
        raise CiRedUnreadable("the workflow file is not YAML") from exc
    return workflow if isinstance(workflow, dict) else {}


def _triggers(blob: bytes) -> Any:
    """The workflow's ``on:``, which YAML 1.1 reads as the key ``True``."""
    workflow = _workflow(blob)
    return workflow.get("on", workflow.get(True))


def dispatchable(blob: bytes) -> bool:
    """Whether a workflow file declares the ``workflow_dispatch`` trigger."""
    triggers = _triggers(blob)
    if isinstance(triggers, str):
        return triggers == DISPATCH_TRIGGER
    if isinstance(triggers, (list, dict)):
        return DISPATCH_TRIGGER in triggers
    return False


def boolean_inputs(blob: bytes) -> frozenset[str]:
    """The boolean inputs a workflow file's ``workflow_dispatch`` trigger declares."""
    triggers = _triggers(blob)
    dispatch = triggers.get(DISPATCH_TRIGGER) if isinstance(triggers, dict) else None
    inputs = dispatch.get("inputs") if isinstance(dispatch, dict) else None
    if not isinstance(inputs, dict):
        return frozenset()
    return frozenset(
        str(name)
        for name, spec in inputs.items()
        if isinstance(spec, dict) and spec.get("type") == "boolean"
    )


def _conjuncts(condition: str) -> list[str]:
    """The parts of ``condition`` that must all hold; the whole of it when an ``||`` joins them."""
    parts, depth = [""], 0
    for token in _TOKEN.findall(condition):
        depth += {"(": 1, ")": -1}.get(token, 0)
        if token == "||" and depth == 0:
            return [condition]
        if token == "&&" and depth == 0:
            parts.append("")
        else:
            parts[-1] += token
    return [part.strip() for part in parts]


def bars_dispatch(condition: object) -> bool:
    """Whether a job's ``if:`` requires an event other than a dispatch.

    Only a plain ``github.event_name == '<other>'`` that must hold is recognised. Any
    other condition reads as one a dispatch may satisfy.
    """
    text = str(condition).strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    events = [_ONE_EVENT.fullmatch(part) for part in _conjuncts(text)]
    return any(match and match[1].lower() != DISPATCH_TRIGGER for match in events)


def undispatchable_jobs(blob: bytes) -> frozenset[str]:
    """The names, as a run lists them, of the jobs whose ``if:`` no dispatch can satisfy."""
    jobs = _workflow(blob).get("jobs")
    if not isinstance(jobs, dict):
        return frozenset()
    return frozenset(
        str(job.get("name") or key)
        for key, job in jobs.items()
        if isinstance(job, dict) and bars_dispatch(job.get("if"))
    )


def skip_input(job: str) -> str:
    """The input that keeps ``job`` out of a dispatch: ``neon-tests`` → ``skip_neon_tests``."""
    return "skip_" + re.sub(r"[^a-z0-9]+", "_", job.lower()).strip("_")
