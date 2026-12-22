# ABOUTME: Tests for shared/scripts/tools/generate_tool_registry.py.
# ABOUTME: Covers --help parsing, config, tracked-file discovery, and that the committed registry is current.

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.git_fixtures import _git, _init_repo


REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL = REPO_ROOT / "shared" / "scripts" / "tools" / "generate_tool_registry.py"
#: The generator takes the project it describes from its own place in the tree.
DEPLOYED = Path("scripts") / "tools" / "generate_tool_registry.py"
REGISTRY = Path("data") / "tool_registry.md"


def _load_module(script_path: Path = CANONICAL):
    """Load a copy of the generator, the canonical one by default, under a unique name."""
    spec = importlib.util.spec_from_file_location("oversteward_tool_registry_shared", script_path)
    assert spec and spec.loader, "spec_from_file_location returned no loader"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def gen():
    return _load_module()


# ---------------------------------------------------------------------------
# Sidecar config loader
# ---------------------------------------------------------------------------


def test_load_registry_config_missing_returns_empty(gen, tmp_path):
    cfg = gen.load_registry_config(tmp_path)
    assert cfg.categories == {}
    assert cfg.package_categories == {}


def test_load_registry_config_parses_toml(gen, tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "tool_registry.toml").write_text(
        '[categories]\ncrawl = "Crawling"\ndb = "Database"\n'
        '[package_categories]\ncli = "CLI"\n',
        encoding="utf-8",
    )
    cfg = gen.load_registry_config(tmp_path)
    assert cfg.categories == {"crawl": "Crawling", "db": "Database"}
    assert cfg.package_categories == {"cli": "CLI"}


def test_normalize_category_uses_config(gen):
    cfg = gen.RegistryConfig(categories={"db": "Database"}, package_categories={})
    assert gen.normalize_category("db", cfg) == "Database"
    assert gen.normalize_category("research", cfg) == "Research"
    assert gen.normalize_category("my_thing", cfg) == "My Thing"


# ---------------------------------------------------------------------------
# Click subcommand parsing
# ---------------------------------------------------------------------------


CLICK_HELP_BASIC = """\
Usage: grantspider [OPTIONS] COMMAND [ARGS]...

  GrantSpider — grant research data pipeline.

Options:
  --version  Show the version and exit.
  --help     Show this message and exit.

Commands:
  audit       Audit-quality commands.
  b2          B2 bucket maintenance.
  cleanup     Cleanup operations.
  hygiene     URL and grant hygiene.
"""

CLICK_HELP_NO_DESC = """\
Usage: tool [OPTIONS] COMMAND [ARGS]...

Commands:
  alpha
  beta
"""

CLICK_HELP_WRAPPED = """\
Usage: tool [OPTIONS] COMMAND [ARGS]...

Commands:
  long        This description wraps onto a second
              continuation line.
  short       One-liner.
"""


def test_parse_click_commands_basic(gen):
    subs = gen.parse_click_commands(CLICK_HELP_BASIC)
    assert [(s.name, s.description) for s in subs] == [
        ("audit", "Audit-quality commands."),
        ("b2", "B2 bucket maintenance."),
        ("cleanup", "Cleanup operations."),
        ("hygiene", "URL and grant hygiene."),
    ]


def test_parse_click_commands_no_description(gen):
    subs = gen.parse_click_commands(CLICK_HELP_NO_DESC)
    assert [(s.name, s.description) for s in subs] == [("alpha", ""), ("beta", "")]


def test_parse_click_commands_wrapped_description(gen):
    subs = gen.parse_click_commands(CLICK_HELP_WRAPPED)
    by_name = {s.name: s.description for s in subs}
    assert "This description wraps onto a second continuation line." in by_name["long"]
    assert by_name["short"] == "One-liner."


def test_parse_click_commands_returns_empty_on_no_block(gen):
    assert gen.parse_click_commands("Usage: tool\n\nOptions:\n  --help") == []


# ---------------------------------------------------------------------------
# argparse subcommand parsing
# ---------------------------------------------------------------------------


ARGPARSE_HELP = """\
usage: tool [-h] {alpha,beta,gamma} ...

A demo tool.

positional arguments:
  {alpha,beta,gamma}
    alpha         Do the alpha thing.
    beta          Do the beta thing.
    gamma         Do the gamma thing.

options:
  -h, --help     show this help message and exit
"""


def test_parse_argparse_subcommands(gen):
    subs = gen.parse_argparse_subcommands(ARGPARSE_HELP)
    assert [(s.name, s.description) for s in subs] == [
        ("alpha", "Do the alpha thing."),
        ("beta", "Do the beta thing."),
        ("gamma", "Do the gamma thing."),
    ]


def test_parse_argparse_subcommands_returns_empty_on_no_block(gen):
    assert gen.parse_argparse_subcommands("usage: tool [-h]\n\noptions:\n  -h help") == []


# ---------------------------------------------------------------------------
# discover_subcommands: tests/test_tool_registry_discovery.py runs it end to end
# ---------------------------------------------------------------------------


def test_discover_subcommands_names_a_command_it_cannot_find(gen):
    """Not an empty list, which would read as a command with no subcommands."""
    with pytest.raises(gen.SubcommandDiscoveryError, match="definitely_not_a_real_command.*not found"):
        gen.discover_subcommands("oversteward_definitely_not_a_real_command_xyz")


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def test_render_console_scripts_section_lists_subcommand_summary(gen):
    entry = gen.ToolEntry(
        name="grantspider",
        location="src/grantspider/cli/__init__.py",
        command="grantspider",
        description="Grant research data pipeline.",
        category="CLI",
        tool_type=gen.ToolType.CONSOLE_SCRIPT,
        subcommands=[
            gen.Subcommand(name="audit", description="Audit-quality commands."),
            gen.Subcommand(name="b2", description="B2 bucket maintenance."),
        ],
    )
    lines = gen._render_console_scripts_section([entry])
    body = "\n".join(lines)
    assert "audit, b2" in body


def test_render_subcommands_section_emits_per_command_tables(gen):
    entry = gen.ToolEntry(
        name="grantspider",
        location="src/grantspider/cli/__init__.py",
        command="grantspider",
        description="Grant research data pipeline.",
        category="CLI",
        tool_type=gen.ToolType.CONSOLE_SCRIPT,
        subcommands=[
            gen.Subcommand(name="audit", description="Audit-quality commands."),
        ],
    )
    body = "\n".join(gen._render_subcommands_section([entry]))
    assert "### `grantspider`" in body
    assert "`grantspider audit`" in body
    assert "Audit-quality commands." in body


def test_render_subcommands_section_returns_empty_when_none(gen):
    entry = gen.ToolEntry(
        name="thing",
        location="src/thing.py",
        command="thing",
        description="A thing.",
        category="General",
        tool_type=gen.ToolType.CONSOLE_SCRIPT,
    )
    assert gen._render_subcommands_section([entry]) == []


# ---------------------------------------------------------------------------
# Tracked-file discovery, run as a user runs it: the script, in a repo of its own
# ---------------------------------------------------------------------------

TOOL = '# ABOUTME: {0}.\n\nif __name__ == "__main__":\n    pass\n'


def _project(root: Path, **tools: str) -> Path:
    """A repo holding the generator and one tracked tool per keyword."""
    files = {f"scripts/{name}.py": TOOL.format(text) for name, text in tools.items()}
    return _init_repo(root, {str(DEPLOYED): CANONICAL.read_text(encoding="utf-8"), **files})


def _generate(root: Path) -> str:
    done = subprocess.run(
        [sys.executable, str(root / DEPLOYED)], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return (root / REGISTRY).read_text(encoding="utf-8")


def test_an_untracked_file_is_left_out_until_it_is_added(tmp_path):
    root = _project(tmp_path / "project", kept="A tracked tool")
    places = ["scripts/scratch.py", "scratch_root.py", "pkg/__main__.py", "pkg/scratch_app.py"]
    for place in places:
        (root / place).parent.mkdir(exist_ok=True)
        (root / place).write_text(TOOL.format("Scratch") + "import streamlit\n", encoding="utf-8")

    before = _generate(root)
    assert "scripts/kept.py" in before
    assert [place for place in places if place in before] == []

    _git(root, "add", *places)
    after = _generate(root)
    assert [place for place in places if place not in after] == []


def test_a_tracked_file_deleted_from_the_tree_is_left_out(tmp_path):
    root = _project(tmp_path / "project", kept="A tracked tool", gone="Another")
    (root / "pkg").mkdir()
    (root / "pkg/__main__.py").write_text(TOOL.format("A module"), encoding="utf-8")
    _git(root, "add", "pkg/__main__.py")
    (root / "scripts/gone.py").unlink()
    (root / "pkg/__main__.py").unlink()

    body = _generate(root)
    assert "scripts/kept.py" in body
    assert "scripts/gone.py" not in body
    assert "pkg/__main__.py" not in body


def test_a_project_git_cannot_list_is_an_error_and_not_an_empty_registry(tmp_path):
    root = _project(tmp_path / "project", kept="A tracked tool")
    shutil.move(root / ".git", tmp_path / "elsewhere")

    done = subprocess.run(
        [sys.executable, str(root / DEPLOYED)],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )

    assert done.returncode != 0
    assert "git could not list the tracked files" in done.stderr
    assert not (root / REGISTRY).exists()


# ---------------------------------------------------------------------------
# The committed registry is current (OS#274)
# ---------------------------------------------------------------------------


def _merge_conflicts(root: Path, ours: str, theirs: str) -> bool:
    merged = subprocess.run(
        ["git", "-C", str(root), "merge-tree", "--write-tree", ours, theirs],
        capture_output=True, text=True,
    )
    assert merged.returncode in (0, 1), merged.stderr
    return merged.returncode == 1


def test_two_branches_that_each_add_a_tool_merge_to_the_registry_both_need(tmp_path):
    """No line is rewritten by every run, and none counts what the other branch also changed."""
    root = _project(tmp_path / "project", alpha="First", mike="Middle", november="Middle too", zulu="Last")
    _generate(root)
    _git(root, "add", str(REGISTRY))
    _git(root, "commit", "-qm", "registry")
    _git(root, "branch", "trunk")
    for name in ("bravo", "yankee"):
        _git(root, "switch", "-qc", name, "trunk")
        (root / f"scripts/{name}.py").write_text(TOOL.format(name), encoding="utf-8")
        _git(root, "add", f"scripts/{name}.py")
        _generate(root)
        _git(root, "add", str(REGISTRY))
        _git(root, "commit", "-qm", name)

    assert not _merge_conflicts(root, "bravo", "yankee")
    _git(root, "merge", "-q", "--no-edit", "bravo")
    merged = (root / REGISTRY).read_text(encoding="utf-8")
    assert merged == _generate(root)


def test_the_committed_registry_is_what_the_generator_writes_now():
    """A tool, or a changed description, cannot ship without its line in the registry."""
    here = _load_module(REPO_ROOT / DEPLOYED)
    fresh = here.render_markdown(here.build_entries())

    assert (REPO_ROOT / REGISTRY).read_text(encoding="utf-8") == fresh, (
        "data/tool_registry.md is not current. `git add` any new tool, then run "
        "`.venv/bin/python scripts/tools/generate_tool_registry.py` and commit the result."
    )
