# ABOUTME: A store write keeps the top-level frontmatter keys it has no field for, byte for byte (OS#700).
# ABOUTME: Every note and store is a synthetic one under a temp path.

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml

from oversteward.dream.consolidate import JudgeResult, MemoryFile, MemoryStore, consolidate
from oversteward.dream.extract import CandidateFact
from oversteward.dream.supersede import supersede

#: The shape Claude Code's own auto-memory writes, quoting and comment included.
EXTRA = "type: feedback\noriginSessionId: \"x\"  # as written\n"
NOTE = (
    "---\nname: a-note\ndescription: a note\n" + EXTRA + "metadata:\n  provenance: claude-inferred\n---\n\nBody.\n"
)


def _front(text: str) -> str:
    return text.split("---\n")[1]


def _store(tmp_path: Path, text: str = NOTE) -> MemoryStore:
    (tmp_path / "a-note.md").write_text(text, encoding="utf-8")
    return MemoryStore(tmp_path)


def _merge(store: MemoryStore) -> str:
    fact = CandidateFact.from_dict(
        {"type": "feedback", "description": "a note", "body": "b", "provenance": "claude-inferred",
         "confidence": "high", "is_procedural": True}
    )

    def judge(_candidate, memories):
        return JudgeResult(similarity=0.95, match=memories[0], merged_body="Merged.\n")

    outcome = consolidate(fact, store, judge=judge, today=date(2026, 1, 2))
    assert outcome.action == "auto-merge"
    return (store.root / "a-note.md").read_text(encoding="utf-8")


def _supersede(store: MemoryStore) -> str:
    supersede(store, "a-note", "another note")
    return (store.root / "a-note.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("write", [_merge, _supersede])
def test_a_write_keeps_unknown_top_level_keys_byte_for_byte(tmp_path: Path, write) -> None:
    text = write(_store(tmp_path))

    assert EXTRA in _front(text)
    assert text != NOTE, "the write itself did not happen"


def test_a_second_write_changes_nothing_more(tmp_path: Path) -> None:
    once = MemoryFile.parse(NOTE, "a-note.md").render()
    assert MemoryFile.parse(once, "a-note.md").render() == once


@pytest.mark.parametrize(
    "extra",
    [
        "tags:\n  - one\n  - two\n",
        "summary: >-\n  folded\n  text\n",
        "summary: |\n  two\n  lines\n",
        "summary: >\n  folded\n  text\n",
        "type: feedback  # keep me\nsummary: |\n  two\n  lines\n",
        "'quoted key': 1\n",
        "originSessionId: null\n",
        "when: 2026-01-02\n",
    ],
)
def test_each_shape_of_value_survives_as_written(extra: str) -> None:
    text = f"---\nname: n\n{extra}description: d\nmetadata: {{}}\n---\n\nBody.\n"
    once = MemoryFile.parse(text, "n.md").render()
    assert extra in _front(once)
    assert yaml.safe_load(_front(once)) == yaml.safe_load(_front(text))
    assert MemoryFile.parse(once, "n.md").render() == once


@pytest.mark.parametrize(
    "front",
    [
        "{name: n, description: d, type: feedback, seen: [1, 2]}",
        "{type: feedback}",
        "name: n\ndescription: d\nmetadata: &m\n  a: 1\ntype: feedback\nseen: *m",
        "  name: n\n  description: d\n  type: feedback\n  metadata:\n    type: reference",
        "  name: n\n  description: d\n  type: feedback",
    ],
    ids=["one line", "one line, unknown only", "alias", "indented", "indented, no metadata"],
)
def test_values_survive_where_their_lines_cannot_be_moved(front: str) -> None:
    """The whole block must read back as it was: a line that parses alone can still land inside ``metadata``."""
    known = {"name": "n", "description": "", "metadata": {}}
    once = MemoryFile.parse(f"---\n{front}\n---\n\nBody.\n", "n.md").render()
    assert yaml.safe_load(_front(once)) == {**known, **yaml.safe_load(front)}
    assert MemoryFile.parse(once, "n.md").render() == once


def test_a_write_to_metadata_leaves_a_key_that_shared_its_value_alone(tmp_path: Path) -> None:
    text = "---\nname: a-note\nmetadata: &m\n  a: 1\nseen: *m\n---\n\nBody.\n"
    after = yaml.safe_load(_front(_supersede(_store(tmp_path, text))))
    assert after["metadata"] == {"a": 1, "superseded_by": "another note"}
    assert after["seen"] == {"a": 1}


def test_known_keys_are_written_once() -> None:
    lines = _front(MemoryFile.parse(NOTE, "a-note.md").render()).splitlines()
    for key in ("name", "description", "metadata", "type", "originSessionId"):
        assert sum(line.startswith(f"{key}:") for line in lines) == 1


def test_a_note_with_only_known_keys_renders_as_before() -> None:
    text = "---\nname: n\ndescription: d\nmetadata:\n  type: feedback\n---\n\nBody.\n"
    assert MemoryFile.parse(text, "n.md").render() == text
