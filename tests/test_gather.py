# ABOUTME: Tests for src/oversteward/gather.py — read-only state extraction (H2-3).
# ABOUTME: Covers managed-block parsing, context gathering, shared-tree hashing, snapshot assembly.

from __future__ import annotations

import hashlib
import json
import runpy
from pathlib import Path

import pytest
import yaml

from oversteward.dev_family import RepoFamilyStatus, gather_family_status
from oversteward.diff import diff_state, exit_code
from oversteward.gather import (
    extract_managed_block,
    gather_context,
    gather_shared_tree,
    gather_state,
)
from oversteward.repo_settings import RepoSettings
from tests.git_fixtures import _git, _init_repo

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

MANAGED_CLAUDE_MD = """<!-- [oversteward:managed | synced: 2026-04-14] -->
@~/.claude/shared/souls/chestertron.md

<!-- [oversteward:managed:end] -->

# Project notes

<!-- [oversteward:local] -->
Nathan's own rules.
<!-- [oversteward:local:end] -->
"""

UNMANAGED_CLAUDE_MD = """@~/.claude/shared/souls/chestertron.md

# Working Guidelines
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class TestExtractManagedBlock:
    def test_present_block_yields_text_and_synced_date(self):
        block = extract_managed_block(MANAGED_CLAUDE_MD)
        assert block["present"] is True
        assert block["synced"] == "2026-04-14"
        assert "souls/chestertron.md" in block["text"]

    def test_absent_block(self):
        block = extract_managed_block(UNMANAGED_CLAUDE_MD)
        assert block == {"present": False, "synced": None, "text": None}


def _ctx(root, **overrides):
    ctx = {
        "id": "demo",
        "type": "vscode",
        "branch": "main",
        "local_path": str(root),
        "claude_md_path": "CLAUDE.md",
        "soul": "chestertron",
    }
    ctx.update(overrides)
    return ctx


def _gather(tmp_path, *contexts, fetch=False):
    """Run the family audit, then gather, as scripts/diff.py does."""
    registry = {"contexts": list(contexts)}
    shared = tmp_path / "canonical"
    shared.mkdir(exist_ok=True)
    rows = gather_family_status(registry, shared, fetch=fetch)
    return gather_state(registry, shared, {}, rows, fetch)


def _one(tmp_path, files, fetch=False, **overrides):
    root = _init_repo(tmp_path / "repo", files)
    (ctx,) = _gather(tmp_path, _ctx(root, **overrides), fetch=fetch)["contexts"]
    return ctx


class TestGatherContext:
    def test_no_local_path_is_unreachable(self):
        ctx = {"id": "remote", "type": "obsidian", "claude_md_path": "x.md"}
        result = gather_context(ctx, None, fetch_requested=False)
        assert result["id"] == "remote"
        assert result["reachable"] is False
        assert result["unreachable_reason"] == "unconfigured"

    def test_local_path_that_is_not_on_disk_is_distinguishable(self, tmp_path):
        """A configured path that doesn't exist is a typo, not an unmanaged repo."""
        (result,) = _gather(tmp_path, _ctx(tmp_path / "nope"))["contexts"]
        assert result["reachable"] is False
        assert result["unreachable_reason"] == "missing-on-disk"
        assert result["local_path"] == str(tmp_path / "nope")

    def test_collects_claude_md_and_managed_block(self, tmp_path):
        result = _one(tmp_path, {"CLAUDE.md": MANAGED_CLAUDE_MD})
        assert result["reachable"] is True
        assert result["claude_md"]["exists"] is True
        assert result["claude_md"]["managed"]["present"] is True
        assert result["claude_md"]["local_block_present"] is True
        assert result["soul"] == "chestertron"

    def test_a_crlf_claude_md_still_yields_its_managed_block(self, tmp_path):
        root = tmp_path / "repo"
        root.mkdir()
        (root / "CLAUDE.md").write_bytes(MANAGED_CLAUDE_MD.replace("\n", "\r\n").encode())
        _init_repo(root, {"README": "x"})
        (result,) = _gather(tmp_path, _ctx(root))["contexts"]
        assert result["claude_md"]["managed"]["present"] is True

    def test_missing_claude_md(self, tmp_path):
        assert _one(tmp_path, {"README": "x"})["claude_md"] == {"exists": False}

    def test_collects_settings_hash_and_gitleaks_baseline(self, tmp_path):
        result = _one(tmp_path, {".claude/settings.json": "{}", ".gitleaksignore": "# baseline"})
        assert result["settings_sha256"] == _sha(b"{}")
        assert result["gitleaksignore_present"] is True

    def test_absent_optional_files_are_none(self, tmp_path):
        result = _one(tmp_path, {"CLAUDE.md": UNMANAGED_CLAUDE_MD})
        assert result["settings_sha256"] is None
        assert result["gitleaksignore_present"] is False

    def test_registry_flags_carried_into_snapshot(self, tmp_path):
        result = _one(
            tmp_path, {"CLAUDE.md": UNMANAGED_CLAUDE_MD}, skip_sow=True, soul_in_local=True
        )
        assert result["skip_sow"] is True
        assert result["soul_in_local"] is True

    def test_declared_references_carried_into_snapshot(self, tmp_path):
        root = _init_repo(tmp_path / "repo", {"CLAUDE.md": UNMANAGED_CLAUDE_MD})
        declared = ["estate-map/demo.md"]
        snapshot = _gather(tmp_path, _ctx(root, references_always_on=declared), _ctx(root, id="b"))
        assert [c["references_always_on"] for c in snapshot["contexts"]] == [declared, []]


class TestOriginRef:
    """The repo's origin ref is read; its working tree never is (OS#64)."""

    def test_a_checkout_behind_origin_reads_what_origin_ships(self, tmp_path):
        root = _init_repo(
            tmp_path / "repo",
            {
                "CLAUDE.md": MANAGED_CLAUDE_MD,
                ".claude/settings.json": "{}",
                ".gitleaksignore": "# baseline",
            },
        )
        (root / "CLAUDE.md").write_text(UNMANAGED_CLAUDE_MD, encoding="utf-8")
        (root / ".claude" / "settings.json").unlink()
        (root / ".gitleaksignore").unlink()
        (result,) = _gather(tmp_path, _ctx(root))["contexts"]
        assert result["claude_md"]["managed"]["present"] is True
        assert result["settings_sha256"] == _sha(b"{}")
        assert result["gitleaksignore_present"] is True

    def test_files_only_in_the_working_tree_are_not_reported(self, tmp_path):
        root = _init_repo(tmp_path / "repo", {"README": "x"})
        (root / "CLAUDE.md").write_text(MANAGED_CLAUDE_MD, encoding="utf-8")
        (root / ".claude").mkdir()
        (root / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
        (root / ".gitleaksignore").write_text("# baseline", encoding="utf-8")
        (result,) = _gather(tmp_path, _ctx(root))["contexts"]
        assert result["claude_md"] == {"exists": False}
        assert result["settings_sha256"] is None
        assert result["gitleaksignore_present"] is False

    def test_the_context_branch_is_the_one_read(self, tmp_path):
        root = _init_repo(tmp_path / "repo", {"CLAUDE.md": MANAGED_CLAUDE_MD}, branch="staging")
        _init_repo(root, {"CLAUDE.md": UNMANAGED_CLAUDE_MD}, branch="main")
        (result,) = _gather(tmp_path, _ctx(root, branch="staging"))["contexts"]
        assert result["claude_md"]["managed"]["present"] is True

    def test_an_absent_ref_is_unread_and_exits_2_never_a_missing_claude_md(self, tmp_path):
        root = _init_repo(tmp_path / "repo", {"CLAUDE.md": MANAGED_CLAUDE_MD})
        findings = diff_state(_gather(tmp_path, _ctx(root, branch="gone")))
        (finding,) = [f for f in findings if f["context"] == "demo"]
        assert (finding["severity"], finding["surface"]) == ("unreadable", "reachability")
        assert "origin/gone absent" in finding["message"]
        assert exit_code(findings) == 2

    def test_a_failed_fetch_is_unread_though_the_old_ref_is_still_there(self, tmp_path):
        result = _one(tmp_path, {"CLAUDE.md": MANAGED_CLAUDE_MD}, fetch=True)
        assert result["reachable"] is False
        assert result["unread"] == "fetch of origin/main failed"

    def test_a_no_fetch_run_reads_the_ref_as_it_stands(self, tmp_path):
        assert _one(tmp_path, {"CLAUDE.md": MANAGED_CLAUDE_MD}, fetch=False)["reachable"] is True


def _clone_behind_its_origin(tmp_path):
    """A clone whose origin has since gained a managed CLAUDE.md, so only a fetch shows it."""
    upstream = _init_repo(tmp_path / "upstream", {"CLAUDE.md": UNMANAGED_CLAUDE_MD})
    _git(upstream, "branch", "-M", "main")
    _git(tmp_path, "clone", "-q", str(upstream), str(tmp_path / "clone"))
    (upstream / "CLAUDE.md").write_text(MANAGED_CLAUDE_MD, encoding="utf-8")
    _git(upstream, "commit", "-qam", "manage")
    return tmp_path / "clone"


class TestFetchedRef:
    def test_a_successful_fetch_is_read_at_what_it_fetched(self, tmp_path):
        clone = _clone_behind_its_origin(tmp_path)
        (result,) = _gather(tmp_path, _ctx(clone), fetch=True)["contexts"]
        assert result["reachable"] is True
        assert result["claude_md"]["managed"]["present"] is True

    def test_the_registry_names_which_claude_md_is_read(self, tmp_path):
        files = {"CLAUDE.md": UNMANAGED_CLAUDE_MD, "docs/CLAUDE.md": MANAGED_CLAUDE_MD}
        result = _one(tmp_path, files, claude_md_path="docs/CLAUDE.md")
        assert result["claude_md"]["managed"]["present"] is True


class TestScripts:
    """Both entry points hand gather the family audit's rows and the fetch they asked for."""

    @pytest.fixture
    def run(self, tmp_path, monkeypatch, capsys):
        def run(name, root, *argv):
            home = tmp_path / "home"
            (home / "shared").mkdir(parents=True)
            registry = {"contexts": [_ctx(root)]}
            (home / "registry.yaml").write_text(yaml.safe_dump(registry), encoding="utf-8")
            script = runpy.run_path(str(SCRIPTS / f"{name}.py"))
            main = script["main"]
            paths = {"repo_root": home, "canonical_shared": home / "shared", "deploy_targets": {}}
            monkeypatch.setitem(main.__globals__, "default_paths", lambda: paths)
            if name == "diff":
                monkeypatch.setitem(main.__globals__, "gather_repo_settings", self._settings_of)
            code = main(*argv)
            return code, json.loads(capsys.readouterr().out)

        return run

    @staticmethod
    def _settings_of(registry):
        """One compliant row per context, so a registry that was not passed shows as no rows."""
        return [RepoSettings(ctx["id"], True, False) for ctx in registry.get("contexts", [])]

    @staticmethod
    def _reachability(findings):
        return [f["message"] for f in findings if f["surface"] == "reachability"]

    def test_diff_reads_a_fetched_repo(self, run, tmp_path):
        code, findings = run("diff", _clone_behind_its_origin(tmp_path), ["--json"])
        assert self._reachability(findings) == []
        assert code != 2

    def test_diff_reports_a_failed_fetch_as_unread(self, run, tmp_path):
        root = _init_repo(tmp_path / "repo", {"CLAUDE.md": MANAGED_CLAUDE_MD})
        code, findings = run("diff", root, ["--json"])
        (message,) = self._reachability(findings)
        assert "fetch of origin/main failed" in message
        assert code == 2

    def test_diff_reports_the_settings_it_read(self, run, tmp_path):
        _, findings = run("diff", _clone_behind_its_origin(tmp_path), ["--json"])
        (settings,) = [f["message"] for f in findings if f["surface"] == "repo-settings"]
        assert settings.startswith("read 1 of 1 dispatch targets")

    def test_gather_reads_a_fetched_repo(self, run, tmp_path):
        _, snapshot = run("gather", _clone_behind_its_origin(tmp_path))
        (ctx,) = snapshot["contexts"]
        assert ctx["claude_md"]["managed"]["present"] is True

    def test_gather_reports_a_failed_fetch_as_unread(self, run, tmp_path):
        root = _init_repo(tmp_path / "repo", {"CLAUDE.md": MANAGED_CLAUDE_MD})
        _, snapshot = run("gather", root)
        assert snapshot["contexts"][0]["unread"] == "fetch of origin/main failed"


class TestGatherSharedTree:
    def test_hashes_files_recursively_with_relative_paths(self, tmp_path):
        (tmp_path / "souls").mkdir()
        (tmp_path / "souls" / "chestertron.md").write_bytes(b"soul")
        (tmp_path / "top.md").write_bytes(b"top")
        tree = gather_shared_tree(tmp_path)
        assert tree == {"souls/chestertron.md": _sha(b"soul"), "top.md": _sha(b"top")}

    def test_skips_pycache_and_mutable_files(self, tmp_path):
        pycache = tmp_path / "scripts" / "__pycache__"
        pycache.mkdir(parents=True)
        (pycache / "m.cpython-312.pyc").write_bytes(b"x")
        (tmp_path / "inbox.md").write_bytes(b"note")
        assert gather_shared_tree(tmp_path) == {}

    def test_missing_root_returns_none(self, tmp_path):
        assert gather_shared_tree(tmp_path / "nope") is None


class TestGatherState:
    def test_assembles_contexts_canonical_and_targets(self, tmp_path):
        repo = _init_repo(tmp_path / "repo", {"CLAUDE.md": MANAGED_CLAUDE_MD})
        canonical = tmp_path / "shared"
        dev = canonical / "scripts" / "dev"
        dev.mkdir(parents=True)
        (dev / "guard_main_worktree.py").write_bytes(b"hook-code")
        target = tmp_path / "deployed"
        target.mkdir()
        (target / "f.md").write_bytes(b"f")

        registry = {
            "contexts": [
                {
                    "id": "demo",
                    "type": "vscode",
                    "local_path": str(repo),
                    "claude_md_path": "CLAUDE.md",
                    "soul": "chestertron",
                }
            ]
        }
        snapshot = gather_state(
            registry,
            canonical_shared=canonical,
            deploy_targets={"wsl": target, "windows": tmp_path / "missing"},
            family_rows=[RepoFamilyStatus("demo", "main", available=True, fetched=False)],
            fetch_requested=False,
        )
        assert snapshot["contexts"][0]["claude_md"]["exists"] is True
        assert [c["id"] for c in snapshot["contexts"]] == ["demo"]
        assert snapshot["deploy_targets"]["wsl"] == {"f.md": _sha(b"f")}
        assert snapshot["deploy_targets"]["windows"] is None
        assert "scripts/dev/guard_main_worktree.py" in snapshot["canonical_shared"]
