# ABOUTME: Deterministic batch glue for the convergent dream cycle — enumerate, gate+prefilter, apply, finalize.
# ABOUTME: The /dream skill drives the in-session LLM seams (extract, judge) and calls these MIDDLE-layer steps.

"""The convergent dream-cycle runner's deterministic steps (design §4, §11).

All three triggers — sign-off, the Stop-hook enqueue, the cron backstop — converge
on the ``/dream`` skill, which is orchestration ONLY: an in-session Claude reads
each transcript, does extraction and judging on the Max subscription (the §14-3
seams), and between those steps calls the helpers here for everything
deterministic:

- :func:`find_unprocessed` — transcripts whose hash is not in the ledger (step 1).
- :func:`build_worksheets` — gate + privacy + Jaccard prefilter, the judge's
  worksheet (steps 2-3), reusing :mod:`oversteward.dream.extract` /
  :mod:`oversteward.dream.consolidate` — no consolidation logic is duplicated.
- :func:`apply_verdicts` — feed each in-session verdict through the existing
  :func:`~oversteward.dream.consolidate.consolidate` write ops (step 3).
- :func:`finalize_run` — index regen, review surface, store-health measurement,
  doc-only commit, ledger record (step 4, batched once per run).

The pending-queue helpers (:func:`enqueue_transcript` etc.) are re-exported from
:mod:`oversteward.dream.ledger` so the stdlib-only Stop hook and this module share
one implementation.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime
from pathlib import Path

from .consolidate import (
    DEFAULT_STORE_PATH,
    CommitResult,
    ConsolidationOutcome,
    FlaggedItem,
    Judge,
    JudgeResult,
    MemoryFile,
    MemoryStore,
    commit_store,
    consolidate,
    flagged_key,
    jaccard_prefilter,
)
from .extract import CandidateFact, parse_candidates, privacy_filter, signal_gate
from .ledger import (
    DEFAULT_QUEUE_PATH,
    ProcessedLedger,
    default_ledger_path,
    drain_queue,
    enqueue_transcript,
    pending_queue_count,
    queued_hashes,
    transcript_hash,
)
from .store_health import DEFAULT_CEILINGS, Ceilings, StoreHealth, assess
from .transcripts import default_projects_root, enumerate_transcripts

log = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_QUEUE_PATH",
    "DEFAULT_LEDGER_PATH",
    "DEFAULT_STORE_PATH",
    "DEFAULT_STORE_REPO",
    "FLAGGED_FILENAME",
    "SKIP_CI_MARKER",
    "DrainResult",
    "FinalizeOptions",
    "FinalizeResult",
    "FlaggedStore",
    "HoldUnreadable",
    "OpenSetWouldShrink",
    "PendingTranscript",
    "RunResults",
    "StateNotNamed",
    "Verdict",
    "Worksheet",
    "apply_verdicts",
    "build_worksheets",
    "collect_flagged",
    "collect_written_paths",
    "default_commit_message",
    "drain_flagged",
    "drain_queue",
    "enqueue_transcript",
    "find_unprocessed",
    "finalize_run",
    "flagged_from_dict",
    "flagged_key",
    "flagged_to_dict",
    "gate_candidates",
    "pending_queue_count",
    "queued_hashes",
    "require_named_state",
    "split_flagged",
]

# The OverSteward repo root (this file is src/oversteward/dream/cycle.py).
OVERSTEWARD_ROOT = Path(__file__).resolve().parents[3]

# Defaults wiring the live operator/cron run. The memory STORE is the private
# steward-memory repo (design §14-1); the LEDGER is OverSteward's data/dream
# idempotency record (component b). Both are injectable everywhere below.
DEFAULT_STORE_REPO = DEFAULT_STORE_PATH.parent
DEFAULT_LEDGER_PATH = default_ledger_path(OVERSTEWARD_ROOT)

# The cycle's only writes are Markdown — a doc-only commit that skips CI (HARD
# CONSTRAINT #2 / acceptance #5).
_COMMIT_PREFIX = "dream: consolidate memory"
SKIP_CI_MARKER = "[skip ci]"

# The durable open set of held flagged items, a per-machine JSONL sibling of the
# ledger (OS#134). The review surface is rebuilt from this full set each run so a
# barren cycle never wipes prior holds; items leave only via an explicit drain.
FLAGGED_FILENAME = "flagged.jsonl"
_FLAGGED_KEY = "key"

# Serialization keys shared across the JSON-shuttle (de)serializers.
_CANDIDATE = "candidate"
_SIMILARITY = "similarity"
_NEAREST_FILENAME = "nearest_filename"

# What a flat-schema hold takes for the ``confidence`` it never recorded.
_FLAT_CONFIDENCE = "medium"


# ---- per-machine state ------------------------------------------------------


class StateNotNamed(RuntimeError):
    """A store write would take its open set or ledger from a linked worktree's own ``data/dream``."""


def require_named_state(named: Mapping[str, str | None], *, root: Path = OVERSTEWARD_ROOT) -> None:
    """Refuse a write whose state paths were left to default in a linked worktree (OS#703).

    ``named`` maps each option to what the caller gave it, None for nothing. The
    defaults sit under ``root``, the tree this module was loaded from. In a linked
    worktree (its ``.git`` is a file) that ``data/dream`` is its own and starts empty,
    so the review surface rebuilt from it would drop every hold the primary checkout
    has, and a ledger row written there goes when the worktree does.
    """
    missing = [option for option, value in named.items() if value is None]
    if missing and (root / ".git").is_file():
        raise StateNotNamed(
            f"{root} is a linked worktree, whose own data/dream is not the live one: name "
            f"{' and '.join(missing)} (the primary checkout's), or run from the primary checkout. "
            "Nothing was written."
        )


# ---- step 1: enumerate unprocessed ------------------------------------------


@dataclass(frozen=True)
class PendingTranscript:
    """One transcript awaiting consolidation (not yet in the ledger)."""

    session_id: str
    path: str
    repo: str
    content_hash: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> PendingTranscript:
        return cls(
            session_id=data["session_id"],
            path=data["path"],
            repo=data["repo"],
            content_hash=data["content_hash"],
        )


def find_unprocessed(
    projects_root: Path, ledger: ProcessedLedger, *, repo: str | None = None
) -> list[PendingTranscript]:
    """Transcripts under ``projects_root`` whose content hash is not in ``ledger``.

    Returned oldest-first so consolidation builds memory chronologically (a later
    session reinforces an earlier fact). Optionally filtered to one ``repo``
    (Phase 1 may run OverSteward-only, design §14-7). A no-op run — nothing
    unprocessed — yields an empty list, the skill's "ledger current" early exit.
    """
    pending: list[PendingTranscript] = []
    for meta in reversed(enumerate_transcripts(projects_root)):
        if repo is not None and meta.repo != repo:
            continue
        content_hash = transcript_hash(meta.path)
        if ledger.is_processed(content_hash):
            continue
        pending.append(
            PendingTranscript(
                session_id=meta.session_id,
                path=str(meta.path),
                repo=meta.repo,
                content_hash=content_hash,
            )
        )
    return pending


# ---- steps 2-3: gate + prefilter worksheet ----------------------------------


def gate_candidates(raw_extractor_output: str) -> list[CandidateFact]:
    """Validate + gate + privacy-filter the in-session extractor's raw JSON output.

    Composes the existing :mod:`oversteward.dream.extract` deterministic steps
    (the extraction LLM call already happened in-session); no logic is duplicated.
    """
    candidates = parse_candidates(raw_extractor_output)
    candidates = signal_gate(candidates)
    return privacy_filter(candidates)


@dataclass
class Worksheet:
    """One surviving candidate plus the prefiltered existing memories to judge it against."""

    candidate: CandidateFact
    prefiltered: list[MemoryFile]

    def to_dict(self) -> dict:
        return {
            _CANDIDATE: self.candidate.to_dict(),
            "prefiltered": [
                {"filename": mem.filename, "description": mem.description}
                for mem in self.prefiltered
            ],
        }


def build_worksheets(
    raw_extractor_output: str, store: MemoryStore, *, top_k: int = 10
) -> list[Worksheet]:
    """Gate the raw candidates, then attach each one's top-K Jaccard-nearest memories.

    The output is what the in-session judge reads: the surviving candidate plus the
    short existing-memory descriptions to score it against (§6 prefilter bounds the
    judge call). Secrets and noise are already dropped by :func:`gate_candidates`.
    """
    candidates = gate_candidates(raw_extractor_output)
    memories = store.memories()
    return [
        Worksheet(candidate=cand, prefiltered=jaccard_prefilter(cand, memories, top_k=top_k))
        for cand in candidates
    ]


# ---- step 3: apply verdicts -------------------------------------------------


@dataclass(frozen=True)
class Verdict:
    """The in-session judge's verdict for one candidate (the §14-3 seam's output).

    ``match_filename`` names the existing memory the judge matched (resolved back
    to the live store object at apply time), so the verdict survives the JSON
    shuttle between the skill's CLI calls.
    """

    similarity: float
    match_filename: str | None = None
    merged_body: str | None = None
    is_contradiction: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Verdict:
        return cls(
            similarity=float(data[_SIMILARITY]),
            match_filename=data.get("match_filename"),
            merged_body=data.get("merged_body"),
            is_contradiction=bool(data.get("is_contradiction", False)),
        )


def _by_filename(memories: list[MemoryFile], filename: str) -> MemoryFile | None:
    for mem in memories:
        if mem.filename == filename:
            return mem
    return None


def _verdict_judge(store: MemoryStore, verdict: Verdict) -> Judge:
    """Wrap a decided verdict as a :data:`~oversteward.dream.consolidate.Judge`.

    The in-session model already judged; this adapter lets the existing
    :func:`consolidate` write pipeline run unchanged (acceptance #4). The matched
    memory is resolved from the live store so an auto-merge mutates the on-disk
    object :func:`consolidate` will write.
    """

    def judge(candidate: CandidateFact, prefiltered: list[MemoryFile]) -> JudgeResult:
        match: MemoryFile | None = None
        if verdict.match_filename is not None:
            match = _by_filename(prefiltered, verdict.match_filename) or _by_filename(
                store.memories(), verdict.match_filename
            )
        return JudgeResult(
            similarity=verdict.similarity,
            match=match,
            merged_body=verdict.merged_body,
            is_contradiction=verdict.is_contradiction,
        )

    return judge


def apply_verdicts(
    judged: list[tuple[CandidateFact, Verdict]],
    store: MemoryStore,
    *,
    today: date,
    session_id: str | None = None,
) -> list[ConsolidationOutcome]:
    """Route each judged candidate through :func:`consolidate` against ``store``.

    Processed sequentially so a freshly-appended file is visible to the next
    candidate's prefilter. Returns the per-candidate outcomes; the caller batches
    :func:`collect_flagged` / :func:`collect_written_paths` for finalize.
    """
    return [
        consolidate(
            candidate,
            store,
            judge=_verdict_judge(store, verdict),
            today=today,
            session_id=session_id,
        )
        for candidate, verdict in judged
    ]


def collect_flagged(outcomes: list[ConsolidationOutcome]) -> list[FlaggedItem]:
    """The flagged items from a batch of outcomes (the review-surface input)."""
    return [outcome.flagged for outcome in outcomes if outcome.flagged is not None]


def collect_written_paths(
    store: MemoryStore, outcomes: list[ConsolidationOutcome]
) -> list[Path]:
    """Deduplicated store paths a batch wrote/merged (the commit's pathspec)."""
    seen: set[Path] = set()
    paths: list[Path] = []
    for outcome in outcomes:
        if outcome.written is None:
            continue
        path = store.root / outcome.written.filename
        if path in seen:
            continue
        seen.add(path)
        paths.append(path)
    return paths


# ---- flagged (de)serialization for the skill's JSON shuttle -----------------


class HoldUnreadable(ValueError):
    """A held entry is not in a shape the review surface can render."""


class OpenSetWouldShrink(RuntimeError):
    """A rewrite of the open set would drop a hold that no drain cleared."""


def flagged_to_dict(item: FlaggedItem) -> dict:
    """Serialize a flagged item to the minimum the review surface renders."""
    return {
        _CANDIDATE: item.candidate.to_dict(),
        "reason": item.reason,
        _SIMILARITY: item.similarity,
        _NEAREST_FILENAME: item.nearest.filename if item.nearest is not None else None,
    }


def _flat_candidate(data: dict) -> dict:
    """The candidate inside a flat-schema hold, whose fields sit at the top level.

    That schema had no ``confidence`` or ``is_procedural``, so an absent or null one
    takes a neutral default.
    """
    names = [f.name for f in fields(CandidateFact)]
    present = {name: data[name] for name in names if data.get(name) is not None}
    return {"confidence": _FLAT_CONFIDENCE, "is_procedural": False, **present}


def flagged_from_dict(data: dict) -> FlaggedItem:
    """Rebuild a flagged item from either schema a hold has been written in.

    The nested one is :func:`flagged_to_dict`'s; the flat one holds the candidate's
    fields at the top level and names the matched note ``match_filename``. The nearest
    note comes back as a stub file. Raises :class:`HoldUnreadable` on anything the
    review surface could not render.
    """
    if not isinstance(data, dict):
        raise HoldUnreadable(f"a hold must be a JSON object, got {type(data).__name__}")
    nearest_filename = data.get(_NEAREST_FILENAME) or data.get("match_filename")
    if nearest_filename is not None and not isinstance(nearest_filename, str):
        raise HoldUnreadable("the nearest note's filename must be a string")
    similarity = data.get(_SIMILARITY)
    if isinstance(similarity, bool) or not isinstance(similarity, (int, float)):
        raise HoldUnreadable("field 'similarity' must be a number")
    if not isinstance(data.get("reason"), str):
        raise HoldUnreadable("field 'reason' must be a string")
    try:
        json.dumps(data, ensure_ascii=False).encode("utf-8")
        candidate = CandidateFact.from_dict(
            data[_CANDIDATE] if _CANDIDATE in data else _flat_candidate(data)
        )
        similarity = float(similarity)
    except (ValueError, OverflowError) as exc:
        raise HoldUnreadable(str(exc)) from exc
    nearest: MemoryFile | None = None
    if nearest_filename:
        nearest = MemoryFile(
            name=Path(nearest_filename).stem,
            description="",
            metadata={},
            body="",
            filename=nearest_filename,
        )
    return FlaggedItem(
        candidate=candidate, reason=data["reason"], similarity=similarity, nearest=nearest
    )


def split_flagged(records: list) -> tuple[list[FlaggedItem], list[str]]:
    """A results file's ``flagged`` list as the items that parse and the raw lines that do not."""
    items: list[FlaggedItem] = []
    unreadable: list[str] = []
    for record in records:
        try:
            items.append(flagged_from_dict(record))
        except HoldUnreadable:
            unreadable.append(json.dumps(record, sort_keys=True))
    return items, unreadable


# ---- durable open set (OS#134 Bug 1) ----------------------------------------


def default_flagged_path(ledger: ProcessedLedger) -> Path:
    """The flagged open set's path — a JSONL sibling of the ledger."""
    return ledger.path.parent / FLAGGED_FILENAME


@dataclass(frozen=True)
class _Hold:
    """One line of the open set: its exact text, and the item in it when it parses."""

    line: str
    item: FlaggedItem | None
    stored_key: str | None
    problem: str = ""

    @property
    def identity(self) -> str:
        """The computed key of a readable hold, else the line itself."""
        return flagged_key(self.item) if self.item is not None else self.line

    def answers_to(self, key: str) -> bool:
        """True for the key the review surface prints and for one stored on the line."""
        return key in (self.identity, self.stored_key)


def _read_hold(line: str) -> _Hold:
    """Parse one line, never raising: an unreadable one comes back with its problem named."""
    key: str | None = None
    try:
        record = json.loads(line)
        if isinstance(record, dict) and isinstance(record.get(_FLAGGED_KEY), str):
            key = record[_FLAGGED_KEY]
        return _Hold(line=line, item=flagged_from_dict(record), stored_key=key)
    except (ValueError, RecursionError) as exc:
        return _Hold(line=line, item=None, stored_key=key, problem=str(exc))


class FlaggedStore:
    """The durable, keyed open set of held flagged items, persisted as JSONL.

    The review surface is rebuilt from the **full** set each run (OS#134 Bug 1):
    :meth:`merge` folds a run's new holds in, de-duped by :func:`flagged_key`, and
    :meth:`drain` is the explicit approve/clear operation. A barren run merges
    nothing and the prior open set survives — the consecutive-run clobber is gone.
    A new line is ``{"key": <key>, ...flagged_to_dict(item)}``.

    A line already on disk is carried over byte for byte, whichever schema it is in
    and whether or not it carries a key: the key is computed on read (OS#334). The one
    exception is a hold this run raises again, whose new line replaces the old one,
    body and stored key included. A line that does not parse is logged, left out of
    the surface, and kept on disk (OS#345).
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def _holds(self) -> list[_Hold]:
        """Every non-blank line. Undecodable bytes survive as surrogates and fail to parse."""
        if not self._path.is_file():
            return []
        text = self._path.read_bytes().decode("utf-8", errors="surrogateescape")
        return [_read_hold(line) for line in text.split("\n") if line.strip()]

    def _write(self, holds: list[_Hold], *, draining: bool = False) -> None:
        """Replace the file. Only a drain may drop a hold that is on disk now."""
        if not draining:
            kept = {hold.identity for hold in holds}
            lost = [hold for hold in self._holds() if hold.identity not in kept]
            if lost:
                raise OpenSetWouldShrink(
                    f"open set would lose {len(lost)} hold(s) without a drain; "
                    f"{self._path} left as it was"
                )
        self._path.parent.mkdir(parents=True, exist_ok=True)
        text = "".join(hold.line + "\n" for hold in holds)
        self._path.write_bytes(text.encode("utf-8", errors="surrogateescape"))

    def _readable(self, holds: list[_Hold]) -> list[FlaggedItem]:
        """The parsed items, warning about each line that has none."""
        items: list[FlaggedItem] = []
        for number, hold in enumerate(holds, start=1):
            if hold.item is not None:
                items.append(hold.item)
                continue
            log.warning(
                "hold %d in %s is unreadable, kept on disk and not surfaced: %s",
                number, self._path, hold.problem,
            )
        return items

    def open_items(self) -> list[FlaggedItem]:
        """Every readable hold currently in the open set, in insertion order."""
        return self._readable(self._holds())

    def unreadable_count(self) -> int:
        """How many lines on disk hold something the surface cannot show."""
        return sum(hold.item is None for hold in self._holds())

    def merge(
        self, items: list[FlaggedItem], unreadable: Sequence[str] = ()
    ) -> list[FlaggedItem]:
        """Fold ``items`` into the open set (de-duped by key); return every readable hold.

        A re-surfaced hold replaces the entry with its key rather than duplicating
        it, and every other entry is kept as it is, so the set only ever grows by
        genuinely new holds. ``unreadable`` lines are appended as they are, once each. Raises
        :class:`OpenSetWouldShrink`, writing nothing, if a hold on disk would be lost.
        """
        holds = self._holds()
        additions = [_hold_of(item) for item in items] + [_read_hold(line) for line in unreadable]
        for new in additions:
            same = [i for i, hold in enumerate(holds) if hold.identity == new.identity]
            if same:
                holds[same[0]] = new
            else:
                holds.append(new)
        self._write(holds)
        return self._readable(holds)

    def drain(self, keys: list[str] | None = None) -> int:
        """Clear approved holds — every readable one, or only the named ``keys``.

        Returns the number removed. This is the explicit approve/drain operation
        the open-set model needs: a hold leaves the set only here, never by a
        later run silently overwriting the surface. An unreadable line was never on
        the surface to be approved, so it clears only when named, by its stored key or
        by the line's exact text.
        """
        holds = self._holds()
        if keys is None:
            kept = [hold for hold in holds if hold.item is None]
        else:
            kept = [hold for hold in holds if not any(hold.answers_to(key) for key in keys)]
        self._write(kept, draining=True)
        return len(holds) - len(kept)


def _hold_of(item: FlaggedItem) -> _Hold:
    key = flagged_key(item)
    line = json.dumps({_FLAGGED_KEY: key, **flagged_to_dict(item)}, sort_keys=True)
    return _Hold(line=line, item=item, stored_key=key)


@dataclass
class DrainResult:
    """What a drain did — items cleared, the rebuilt surface, the remaining count."""

    drained: int
    review_path: Path
    remaining: int


def drain_flagged(
    store: MemoryStore,
    flagged_store: FlaggedStore,
    *,
    keys: list[str] | None = None,
) -> DrainResult:
    """Approve/clear holds, then rebuild ``MEMORY_REVIEW.md`` from what remains.

    Clears the named ``keys`` (or ALL when ``keys`` is None) from the open set and
    regenerates the review surface from the survivors — the explicit drain the
    open-set model needs (OS#134). Does NOT commit; the caller batches the
    store-repo commit, matching :func:`finalize_run`'s split.
    """
    drained = flagged_store.drain(keys)
    remaining = flagged_store.open_items()
    review_path = store.write_review_surface(remaining)
    return DrainResult(drained=drained, review_path=review_path, remaining=len(remaining))


# ---- step 4: finalize (batched once per run) --------------------------------


def default_commit_message(processed: list[PendingTranscript]) -> str:
    """The doc-only, CI-skipping commit message for a cycle (acceptance #5)."""
    count = len(processed)
    plural = "" if count == 1 else "s"
    return f"{_COMMIT_PREFIX} ({count} session{plural}) {SKIP_CI_MARKER}"


@dataclass
class RunResults:
    """The batch outputs one cycle accumulated across transcripts, ready to finalize.

    Mirrors the JSON the skill assembles between ``apply`` and ``finalize`` (each
    transcript's flagged items + written paths, plus the processed-transcript list).
    ``unreadable_flagged`` carries the raw JSON of flagged items that did not parse.
    """

    flagged: list[FlaggedItem] = field(default_factory=list)
    written_paths: list[Path] = field(default_factory=list)
    unreadable_flagged: list[str] = field(default_factory=list)
    processed: list[PendingTranscript] = field(default_factory=list)


@dataclass
class FinalizeResult:
    """What the once-per-run finalize did — index, review, store health, commit, ledger, queue."""

    index_path: Path
    review_path: Path
    commit: CommitResult
    recorded: list[str] = field(default_factory=list)
    queue_drained: int = 0
    open_flagged: int = 0
    unreadable_flagged: int = 0
    store_health: StoreHealth | None = None


def _record_processed(
    ledger: ProcessedLedger, processed: list[PendingTranscript], now: datetime | None
) -> list[str]:
    """Record every processed transcript (even barren ones); return new session ids."""
    return [
        transcript.session_id
        for transcript in processed
        if ledger.record(
            transcript.session_id, transcript.content_hash, Path(transcript.path), now=now
        )
    ]


@dataclass(frozen=True)
class FinalizeOptions:
    """Optional finalize knobs. ``repo_root`` defaults to the store's parent.

    ``flagged_path`` is the durable open set; it defaults to a JSONL sibling of
    the ledger so a test's temp ledger keeps its open set isolated.
    ``dangling_before`` is the dangling-link snapshot taken before the run ruled
    on its queue; without it the store-health line reports ruled as unmeasured.
    """

    repo_root: Path | None = None
    message: str | None = None
    now: datetime | None = None
    queue_path: Path | None = None
    flagged_path: Path | None = None
    ceilings: Ceilings = DEFAULT_CEILINGS
    dangling_before: frozenset[str] | None = None


def _rebuild_surfaces(
    store: MemoryStore,
    ledger: ProcessedLedger,
    results: RunResults,
    flagged_path: Path | None,
) -> tuple[Path, Path, int, int]:
    """Regenerate the index and rebuild the review surface from the FULL open set.

    The run's holds are merged into the durable :class:`FlaggedStore` (de-duped by
    key) and the survivors render ``MEMORY_REVIEW.md``, so a barren run can no
    longer wipe prior unreviewed state (OS#134 Bug 1). Returns the index path, the
    review path, the number of holds surfaced, and the number of unreadable lines
    kept on disk but not surfaced. Raises :class:`OpenSetWouldShrink` before the
    review surface is touched if a hold on disk would be lost.
    """
    index_path = store.regenerate_index()
    path = flagged_path if flagged_path is not None else default_flagged_path(ledger)
    flagged_store = FlaggedStore(path)
    open_set = flagged_store.merge(results.flagged, results.unreadable_flagged)
    review_path = store.write_review_surface(open_set)
    return index_path, review_path, len(open_set), flagged_store.unreadable_count()


def _measure_store(store: MemoryStore, repo_root: Path, opts: FinalizeOptions) -> StoreHealth:
    """The store-health measurement finalize embeds, dated by ``opts.now`` (default today)."""
    return assess(
        store,
        repo_root,
        today=opts.now.date() if opts.now is not None else date.today(),
        ceilings=opts.ceilings,
        dangling_before=opts.dangling_before,
    )


def finalize_run(
    store: MemoryStore,
    results: RunResults,
    ledger: ProcessedLedger,
    options: FinalizeOptions | None = None,
) -> FinalizeResult:
    """Regenerate the index + review surface, commit (doc-only), record the ledger.

    Batched once per cycle (step 4). Each processed transcript is recorded even when
    it yielded no facts, so a barren session is not re-processed next run. The commit
    is the audit trail; the ledger update is local idempotency state. The review
    surface is rebuilt from the full open set (see :func:`_rebuild_surfaces`).

    The commit stages only this run's written paths, both indexes (``MEMORY.md`` and
    ``MEMORY_FULL.md``) and the review surface, so another session's uncommitted
    memory files stay out of it (OS#679).

    The store is measured after the surfaces are rebuilt and before the commit, so
    a measurement that raises :class:`~oversteward.dream.store_health.StoreUnreadable`
    leaves no commit and no ledger row. Over a ceiling is reported, never raised.
    """
    opts = options or FinalizeOptions()
    repo_root = opts.repo_root if opts.repo_root is not None else store.root.parent
    index_path, review_path, open_flagged, unreadable = _rebuild_surfaces(
        store, ledger, results, opts.flagged_path
    )
    health = _measure_store(store, repo_root, opts)
    message = opts.message or default_commit_message(results.processed)
    commit = commit_store(
        repo_root,
        [*results.written_paths, index_path, store.full_index_path, review_path],
        message,
    )
    drained = drain_queue(opts.queue_path, ledger) if opts.queue_path is not None else 0
    return FinalizeResult(
        index_path=index_path,
        review_path=review_path,
        commit=commit,
        open_flagged=open_flagged,
        unreadable_flagged=unreadable,
        recorded=_record_processed(ledger, results.processed, opts.now),
        queue_drained=drained,
        store_health=health,
    )
