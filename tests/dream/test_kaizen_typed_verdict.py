# ABOUTME: `kaizen resolve` refuses to promote a procedural lesson to prose alone (OS#439).
# ABOUTME: Synthetic ledgers, reports and mechanism files; nothing touches the live ledger.

"""A promoted procedural lesson names a mechanism that exists, or a budget that re-opens it."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

CLUSTER = "a rule nobody follows until a hook does"
_EXIT_OK, _EXIT_REFUSED = 0, 1


def _cli():
    path = Path(__file__).resolve().parents[2] / "scripts" / "dream.py"
    spec = importlib.util.spec_from_file_location("dream_cli_typed_verdict", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A repo holding a hook, a document and a build file."""
    for name in (
        "hooks/guard.py", "docs/rules.md", "docs/marked.md", "Makefile", "bin/gate", "notes/plain",
        "estate-map.yaml", "data/rows.json", "workflows/ci.yml", ".github/workflows/ci.yml",
        "pyproject.toml", ".pre-commit-config.yaml", ".claude/settings.json",
    ):  # fmt: skip
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    (tmp_path / "bin/gate").chmod(0o755)
    (tmp_path / "docs/marked.md").chmod(0o755)
    (tmp_path / "notes/plain").chmod(0o644)
    return tmp_path


@pytest.fixture
def resolve(root: Path):
    ledger = root / "kaizen.json"

    def _resolve(note: str | None, *extra: str, key: str = "cluster:abc", verdict: str = "promoted"):
        argv = ["kaizen", "resolve", "--key", key, "--verdict", verdict, "--today", "2026-12-01"]
        argv += ["--repo-root", str(root), "--ledger", str(ledger), *extra]
        code = _cli().main(argv + (["--note", note] if note is not None else []))
        rows = json.loads(ledger.read_text(encoding="utf-8"))["verdicts"] if ledger.exists() else {}
        return code, rows.get(key)

    return _resolve


class TestRefused:
    @pytest.mark.parametrize(
        "note",
        [
            None,
            "→ CLAUDE.md § Verification",
            "a hook, a gate and a test would each see this",
            "mechanism: a hook",
            "mechanism: hooks/absent.py",
            "mechanism: docs/rules.md",
            "mechanism: docs/marked.md",
            "mechanism: estate-map.yaml",
            "mechanism: data/rows.json",
            "mechanism: workflows/ci.yml",
            "mechanism: hooks",
            "mechanism: notes/plain",
            "mechanism:",
            "budget: some",
            "budget: 0",
        ],
    )
    def test_a_note_with_no_checkable_commitment_records_nothing(self, resolve, capsys, note) -> None:
        code, row = resolve(note)
        assert (code, row) == (_EXIT_REFUSED, None)
        said = capsys.readouterr().err
        for shape in ("mechanism: <path>", "budget: <n>", "--verdict deferred", "--kind dispositional"):
            assert shape in said

    def test_a_missing_mechanism_is_named(self, resolve, capsys) -> None:
        resolve("mechanism: hooks/absent.py")
        assert "hooks/absent.py" in capsys.readouterr().err

    def test_an_issue_cannot_promise_a_budget_nothing_counts(self, resolve, capsys) -> None:
        code, row = resolve("budget: 2", key="issue:oversteward#1")
        assert (code, row) == (_EXIT_REFUSED, None)
        assert "nothing counts an issue's recurrences" in capsys.readouterr().err


class TestAccepted:
    @pytest.mark.parametrize(
        "note",
        [
            "mechanism: hooks/guard.py (OS#434)",
            "procedural, 22 members. Mechanism: `hooks/guard.py`, wired in CI",
            "mechanism: hooks/guard.py; prose too",
            "It is enforced now. mechanism: hooks/guard.py.",
            "mechanism: docs/rules.md, and mechanism: hooks/guard.py",
            "mechanism: Makefile",
            "mechanism: bin/gate",
            "mechanism: .github/workflows/ci.yml",
            "mechanism: pyproject.toml",
            "mechanism: .pre-commit-config.yaml",
            "mechanism: .claude/settings.json",
        ],
    )
    def test_a_mechanism_that_exists_is_recorded(self, resolve, note) -> None:
        code, row = resolve(note)
        assert code == _EXIT_OK
        assert (row["verdict"], row["note"], row["kind"]) == ("promoted", note, "procedural")

    def test_a_mechanism_in_another_checkout_is_named_by_its_whole_path(self, resolve, root) -> None:
        code, _ = resolve(f"mechanism: {root / 'hooks/guard.py'}", "--repo-root", "/nonexistent")
        assert code == _EXIT_OK

    def test_a_mechanism_may_be_named_from_the_home_directory(self, resolve, root, monkeypatch) -> None:
        monkeypatch.setenv("HOME", str(root))
        code, _ = resolve("mechanism: ~/hooks/guard.py", "--repo-root", "/nonexistent")
        assert code == _EXIT_OK

    def test_a_budget_is_stored_with_the_verdict(self, resolve) -> None:
        code, row = resolve("prose only: docs/rules.md. budget: 2 more recurrences re-open this")
        assert (code, row["budget"]) == (_EXIT_OK, 2)

    def test_a_dispositional_lesson_promotes_to_prose_and_says_it_did(self, resolve) -> None:
        code, row = resolve("→ CLAUDE.md § Tone", "--kind", "dispositional")
        assert (code, row["kind"]) == (_EXIT_OK, "dispositional")

    @pytest.mark.parametrize("verdict", ["declined", "deferred"])
    def test_the_other_verdicts_ask_for_nothing(self, resolve, verdict) -> None:
        code, row = resolve(None, verdict=verdict)
        assert (code, row["verdict"]) == (_EXIT_OK, verdict)


class TestTheBudgetReopens:
    def _next(self, root: Path, capsys, row: dict, *seen: tuple[str | None, str]) -> str:
        """`kaizen next` over one cluster seen in ``(pr, date)`` notes, already ruled on.

        A ``repo:date`` puts that note in another repo.
        """
        from oversteward.dream.kaizen import candidate_key
        from oversteward.dream.promotion import build_worklist

        report = {
            "clustering": {"mode": "semantic", "degraded": False},
            "per_repo_counts": [{"repo": "oversteward", "count": 400}],
            "candidate_lessons": [
                {
                    "canonical_text": CLUSTER,
                    "count": len(seen),
                    "repos": ["oversteward"],
                    "items": [
                        {
                            "repo": day.rpartition(":")[0] or "oversteward",
                            "pr": pr,
                            "date": day.rpartition(":")[2],
                            "bullet": "[tooling] x → promote: doctrine",
                        }
                        for pr, day in seen
                    ],
                }
            ],
        }
        key = candidate_key(build_worklist(report)[0])
        (root / "report.json").write_text(json.dumps(report), encoding="utf-8")
        (root / "k.json").write_text(json.dumps({"verdicts": {key: row}}), encoding="utf-8")
        argv = ["kaizen", "next", "--report", str(root / "report.json"), "--ledger", str(root / "k.json")]
        assert _cli().main(argv) == _EXIT_OK
        return capsys.readouterr().out

    BEFORE = (("os#1", "2026-11-20"), ("os#2", "2026-11-25"), ("os#3", "2026-12-01"))
    ROW = {"verdict": "promoted", "on": "2026-12-01", "note": "budget: 2", "budget": 2}

    def test_a_spent_budget_puts_the_item_back_and_says_why(self, root, capsys) -> None:
        after = (("os#4", "2026-12-02"), ("os#5", "2026-12-09"))
        said = self._next(root, capsys, self.ROW, *self.BEFORE, *after)
        assert CLUSTER in said
        assert "re-opened: 2 recurrence(s) since it was promoted on 2026-12-01, budget 2" in said

    def test_an_unspent_budget_keeps_it_closed(self, root, capsys) -> None:
        """The verdict's own day is not a recurrence after it."""
        said = self._next(root, capsys, self.ROW, *self.BEFORE, ("os#4", "2026-12-02"))
        assert "Nothing queued" in said

    def test_two_bullets_in_one_pull_request_are_one_recurrence(self, root, capsys) -> None:
        after = (("os#4", "2026-12-02"), ("os#4", "2026-12-02"))
        assert "Nothing queued" in self._next(root, capsys, self.ROW, *self.BEFORE, *after)

    @pytest.mark.parametrize(
        "after",
        [
            ((None, "2026-12-02"), (None, "2026-12-09")),
            ((None, "2026-12-02"), (None, "grantspider:2026-12-02")),
            (("#4", "2026-12-02"), ("#4", "grantspider:2026-12-02")),
            (("#4", "2026-12-02"), ("#5", "2026-12-02")),
        ],
        ids=["two-days", "two-repos", "one-number-in-two-repos", "two-numbers-in-one-day"],
    )
    def test_two_notes_are_two_recurrences_with_or_without_a_pull_request(self, root, capsys, after) -> None:
        """Notes leave `pr:` out (OS#696), so Fiscus reports null for nearly all of them."""
        assert "re-opened: 2 recurrence(s)" in self._next(root, capsys, self.ROW, *self.BEFORE, *after)

    def test_nameless_notes_of_one_repo_and_day_are_one_recurrence(self, root, capsys) -> None:
        """Nothing in the report tells two bullets of one note from two notes."""
        after = ((None, "2026-12-02"), (None, "2026-12-02"))
        assert "Nothing queued" in self._next(root, capsys, self.ROW, *self.BEFORE, *after)

    def test_a_verdict_recorded_before_budgets_stays_final(self, root, capsys) -> None:
        row = {"verdict": "promoted", "on": "2026-12-01", "note": "budget: 2 more"}
        after = (("os#4", "2026-12-02"), ("os#5", "2026-12-09"))
        assert "Nothing queued" in self._next(root, capsys, row, *self.BEFORE, *after)
