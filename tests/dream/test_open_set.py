# ABOUTME: Tests that held items survive a finalize: either schema, a malformed line, a barren run (OS#334, OS#345).
# ABOUTME: Every hold here is synthetic; stores, ledgers and open sets are temp paths.

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

import pytest

from oversteward.dream import cycle
from oversteward.dream.consolidate import REVIEW_FILENAME, FlaggedItem, MemoryStore, flagged_key
from oversteward.dream.extract import CandidateFact, CandidateValidationError
from oversteward.dream.ledger import ProcessedLedger

FIXTURE = Path(__file__).parent / "fixtures" / "flagged-legacy-and-current.jsonl"
LEGACY, CURRENT = FIXTURE.read_text(encoding="utf-8").splitlines()
LEGACY_TEXT = "legacy hold: the widget rule changed"
CURRENT_TEXT = "current hold: the gadget rule changed"


@pytest.fixture
def run(tmp_path: Path):
    """Finalize over ``flagged.jsonl`` in a temp store repo; returns the finalize result."""
    repo = tmp_path / "steward-memory"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "t@example.com"],
                 ["config", "user.name", "T"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("bytes")
    pending = cycle.PendingTranscript("s1", str(transcript), "oversteward", "h1")

    def finalize(**results) -> cycle.FinalizeResult:
        return cycle.finalize_run(
            MemoryStore(repo / "memory"),
            cycle.RunResults(processed=[pending], **results),
            ProcessedLedger(tmp_path / "ledger.jsonl"),
            cycle.FinalizeOptions(repo_root=repo, flagged_path=tmp_path / "flagged.jsonl"),
        )

    return finalize


def _disk(tmp_path: Path, *lines: str | bytes) -> Path:
    path = tmp_path / "flagged.jsonl"
    path.write_bytes(b"".join(
        (line if isinstance(line, bytes) else line.encode()) + b"\n" for line in lines
    ))
    return path


def _item(description: str, body: str = "b") -> FlaggedItem:
    return cycle.flagged_from_dict(
        {
            "candidate": {"type": "user", "description": description, "body": body,
                          "provenance": "claude-inferred", "confidence": "high",
                          "is_procedural": False},
            "reason": "r", "similarity": 0.9, "nearest_filename": "near.md",
        }
    )


def _without(line: str, *names: str) -> str:
    return json.dumps({k: v for k, v in json.loads(line).items() if k not in names})


# ---- both schemas across a finalize ------------------------------------------


def test_a_barren_finalize_surfaces_and_keeps_a_legacy_and_a_current_hold(run, tmp_path) -> None:
    path = _disk(tmp_path, LEGACY, CURRENT)
    before = path.read_bytes()

    result = run()

    assert result.open_flagged == 2
    assert result.unreadable_flagged == 0
    assert result.recorded == ["s1"]
    assert path.read_bytes() == before
    surface = result.review_path.read_text(encoding="utf-8")
    assert f"## {LEGACY_TEXT}" in surface and f"## {CURRENT_TEXT}" in surface
    assert "feedback_widget.md" in surface and "Synthetic body one." in surface


def test_whitespace_around_a_carried_line_is_kept(run, tmp_path) -> None:
    path = _disk(tmp_path, f"  {LEGACY} \r", f"{CURRENT}\t", " {broken \r")
    before = path.read_bytes()
    result = run()
    assert (result.open_flagged, result.unreadable_flagged) == (2, 1)
    assert path.read_bytes() == before


@pytest.mark.parametrize("line", [LEGACY, CURRENT])
def test_a_hold_without_a_key_survives_a_finalize(run, tmp_path, line) -> None:
    """OS#334's wipe: a migrated entry lost its key and the rebuild dropped it."""
    keyless = _without(line, "key")
    path = _disk(tmp_path, keyless)

    result = run(flagged=[_item("a hold from this run")])

    assert result.open_flagged == 2
    assert path.read_text().splitlines()[0] == keyless
    assert "a hold from this run" in path.read_text()


def test_a_legacy_hold_reads_as_the_item_it_described() -> None:
    item = cycle.flagged_from_dict(json.loads(LEGACY))
    assert (item.candidate.type, item.candidate.description) == ("feedback", LEGACY_TEXT)
    assert (item.candidate.confidence, item.candidate.is_procedural) == ("medium", False)
    assert item.nearest is not None and item.nearest.filename == "feedback_widget.md"
    assert item.similarity == 0.91


def test_a_legacy_hold_keeps_the_confidence_and_optional_fields_it_has() -> None:
    record = {**json.loads(LEGACY), "confidence": "low", "is_procedural": True,
              "tier": None, "scope": ["fiscus"]}
    candidate = cycle.flagged_from_dict(record).candidate
    assert (candidate.confidence, candidate.is_procedural) == ("low", True)
    assert (candidate.tier, candidate.scope) == (None, ["fiscus"])


def test_a_legacy_hold_with_null_fields_takes_the_defaults() -> None:
    record = {**json.loads(LEGACY), "confidence": None, "is_procedural": None}
    assert cycle.flagged_from_dict(record) == cycle.flagged_from_dict(json.loads(LEGACY))


def test_a_resurfaced_legacy_hold_collapses_onto_its_line(tmp_path) -> None:
    store = cycle.FlaggedStore(_disk(tmp_path, LEGACY, CURRENT))
    again = cycle.flagged_from_dict(json.loads(LEGACY))
    assert [i.candidate.description for i in store.merge([again])] == [LEGACY_TEXT, CURRENT_TEXT]


# ---- null optional fields ------------------------------------------------------


@pytest.mark.parametrize("name", ["tier", "scope", "digest", "superseded_by"])
def test_a_null_optional_field_reads_as_absent(name) -> None:
    lean = json.loads(CURRENT)["candidate"]
    assert CandidateFact.from_dict({**lean, name: None}) == CandidateFact.from_dict(lean)


@pytest.mark.parametrize("name", ["confidence", "body"])
def test_a_null_required_field_is_still_refused(name) -> None:
    with pytest.raises(CandidateValidationError, match=f"'{name}' must be a string"):
        CandidateFact.from_dict({**json.loads(CURRENT)["candidate"], name: None})


# ---- a malformed line ------------------------------------------------------------

MALFORMED = {
    "not json": b'{"candidate": {"type": "user"',
    "not an object": b'["a", "list"]',
    "no candidate fields": b'{"reason": "r", "similarity": 0.9}',
    "candidate is a string": b'{"candidate": "x", "reason": "r", "similarity": 0.9}',
    "bad enum": CURRENT.replace('"project"', '"nonsense"').encode(),
    "similarity is text": CURRENT.replace("0.88", '"high"').encode(),
    "similarity is null": CURRENT.replace("0.88", "null").encode(),
    "similarity overflows": CURRENT.replace("0.88", "1" + "0" * 400).encode(),
    "similarity is a boolean": CURRENT.replace("0.88", "true").encode(),
    "reason is null": json.dumps({**json.loads(CURRENT), "reason": None}).encode(),
    "reason missing": _without(CURRENT, "reason").encode(),
    "nearest is a number": CURRENT.replace('"project_gadget.md"', "7").encode(),
    "undecodable byte": CURRENT.replace("two", "tw\u00ff").encode("latin-1"),
    "lone surrogate": CURRENT.replace("two", "\\ud800").encode(),
    "nested too deep": b"[" * 200_000,
    "raw line separator": b"broken \xe2\x80\xa8 line",
}


@pytest.mark.parametrize("bad", MALFORMED.values(), ids=MALFORMED.keys())
def test_a_malformed_hold_is_logged_and_kept_across_a_finalize(run, tmp_path, caplog, bad) -> None:
    path = _disk(tmp_path, CURRENT, bad)
    before = path.read_bytes()

    with caplog.at_level(logging.WARNING, logger="oversteward.dream.cycle"):
        result = run()

    assert path.read_bytes() == before
    assert (result.open_flagged, result.unreadable_flagged) == (1, 1)
    assert result.recorded == ["s1"]
    warnings = [r.getMessage() for r in caplog.records]
    assert len(warnings) == 1
    assert warnings[0].startswith(f"hold 2 in {path} is unreadable, kept on disk")
    assert "Synthetic" not in warnings[0]


def test_a_malformed_hold_survives_a_run_that_adds_one(run, tmp_path) -> None:
    path = _disk(tmp_path, "{broken")
    assert run(flagged=[_item("new")]).open_flagged == 1
    lines = path.read_text().splitlines()
    assert lines[0] == "{broken" and len(lines) == 2


def test_this_runs_unreadable_flag_is_kept_once_not_dropped(run, tmp_path) -> None:
    good = cycle.flagged_to_dict(_item("good"))
    items, unreadable = cycle.split_flagged([good, {"reason": "half written"}])
    for _ in range(2):  # a retried finalize hands over the same results
        result = run(flagged=items, unreadable_flagged=unreadable)
    assert (result.open_flagged, result.unreadable_flagged) == (1, 1)
    lines = (tmp_path / "flagged.jsonl").read_text().splitlines()
    assert len(lines) == 2 and lines[1] == '{"reason": "half written"}'


# ---- the shrink guard --------------------------------------------------------------


def test_a_rebuild_that_would_lose_a_hold_fails_without_writing(run, tmp_path, monkeypatch) -> None:
    path = _disk(tmp_path, LEGACY, CURRENT, "{broken")
    before = path.read_bytes()
    real = cycle.FlaggedStore._holds
    reads = []

    def forgetful(self):
        # The first read is merge's; the guard's own read then sees the whole file.
        reads.append(1)
        holds = real(self)
        return holds[:drop_from] if len(reads) == 1 else holds

    for drop_from, lost in ((2, 1), (0, 3)):
        reads.clear()
        monkeypatch.setattr(cycle.FlaggedStore, "_holds", forgetful)
        # As many holds arrive as are lost, so a guard that only counted would pass.
        with pytest.raises(cycle.OpenSetWouldShrink, match=f"lose {lost} hold"):
            run(flagged=[_item(f"new {n}") for n in range(lost)])
        monkeypatch.undo()
        assert path.read_bytes() == before
        assert not (tmp_path / "steward-memory" / "memory" / REVIEW_FILENAME).exists()
        assert not (tmp_path / "ledger.jsonl").exists()


# ---- drain -----------------------------------------------------------------------


@pytest.mark.parametrize("form", ["stored", "surfaced"])
def test_a_legacy_hold_drains_by_its_stored_key_and_by_the_surfaced_one(tmp_path, form) -> None:
    path = _disk(tmp_path, LEGACY, CURRENT)
    surfaced = flagged_key(cycle.flagged_from_dict(json.loads(LEGACY)))
    assert surfaced != "aaaabbbbcccc"
    key = "aaaabbbbcccc" if form == "stored" else surfaced
    assert cycle.FlaggedStore(path).drain([key]) == 1
    assert path.read_text() == CURRENT + "\n"


def test_draining_everything_leaves_a_hold_that_was_never_surfaced(tmp_path) -> None:
    named = '{"key": "deadbeef", "reason": "r"}'
    path = _disk(tmp_path, LEGACY, "{broken", CURRENT, named)
    store = cycle.FlaggedStore(path)
    result = cycle.drain_flagged(MemoryStore(tmp_path / "memory"), store)
    assert (result.drained, result.remaining) == (2, 0)
    assert path.read_text() == f"{{broken\n{named}\n"
    assert store.drain(["deadbeef"]) == 1
    assert path.read_text() == "{broken\n"
    assert store.drain(["{broken"]) == 1
    assert path.read_text() == ""
