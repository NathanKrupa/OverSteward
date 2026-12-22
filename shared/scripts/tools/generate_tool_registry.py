# ABOUTME: Canonical tool-registry generator — shared across pickup repos (AG, GS, FI, OS, …).
# ABOUTME: Source lives at OverSteward/shared/scripts/tools/; deployed to <repo>/scripts/tools/.

"""
Tool Registry Generator
=======================
Introspects the codebase to discover all CLI tools, scripts, and entry points.
Outputs a structured markdown file at ``data/tool_registry.md``.

Discovery sources:
  1. Console scripts from pyproject.toml ``[project.scripts]``
  2. Runnable scripts in ``scripts/`` (detected via ABOUTME, argparse, click, ``__main__``)
  3. Module entry points (``__main__.py`` files)
  4. Streamlit apps
  5. Root-level runnable scripts

Files are found through ``git ls-files``, so an untracked scratch script is never
listed, and a new tool is listed once it has been ``git add``-ed.

The output carries no timestamp and no totals. A line that every regeneration
rewrites makes any two branches that each add a tool conflict, and a total goes
wrong when both merge.

A repo that declares no console scripts can therefore hold the committed file to an
exact comparison with a fresh render. One that does cannot: those rows are found
through ``pyproject.toml``, not git, and their subcommands depend on what is
installed where the generator runs.

Console scripts are augmented with **subcommand discovery**: each console script
is invoked with ``--help`` (subprocess, timeout) and the resulting ``Commands:``
block (Click) or ``{a,b,c}`` subparsers block (argparse) is parsed. The script is
looked up in the running interpreter's own ``bin`` directory first, then on PATH.
A declared script that cannot be looked at — not found, not runnable, ``--help``
timing out or exiting non-zero, or a Click group whose commands do not parse —
stops the run with exit 2 and no registry written, so that "could not look" does not
write the same file as "has no subcommands". ``discover_subcommands`` names the two
shapes of group that still can.

Project-specific category names live in an optional sidecar at
``data/tool_registry.toml``:

    [categories]              # scripts/<dir> → display name
    crawl = "Crawling"
    db = "Database"

    [package_categories]      # src/<package>/<subpkg> → display name
    cli = "CLI"

Description extraction priority:
  ABOUTME comments > module docstring > argparse description > Click docstring
"""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


# ---------------------------------------------------------------------------
# Convention strings
# ---------------------------------------------------------------------------

_ABOUTME_PREFIX = "ABOUTME:"
_ABOUTME_HASH_PREFIX = "# ABOUTME:"
_SCRIPTS_DIR_NAME = "scripts"
_DEFAULT_CATEGORY = "general"
_PY_EXT = ".py"
_MAIN_MODULE = "__main__.py"
_DISCOVERY_FAILED_EXIT = 2
_MD_RULE = "---"
_MD_CELL_SEP = " | "
_MD_DIVIDER_CELL = "---"

_HELP_TIMEOUT_SECONDS = 10
_HELP_FLAG = "--help"


def _md_section_separator() -> list[str]:
    return ["", _MD_RULE, ""]


def _md_row(cells: tuple[str, ...]) -> str:
    return "| " + _MD_CELL_SEP.join(cells) + " |"


def _md_divider_row(column_count: int) -> str:
    return _md_row((_MD_DIVIDER_CELL,) * column_count)


# ---------------------------------------------------------------------------
# Sidecar config loader
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RegistryConfig:
    """Project-specific category overrides loaded from ``data/tool_registry.toml``."""

    categories: dict[str, str] = field(default_factory=dict)
    package_categories: dict[str, str] = field(default_factory=dict)


def load_registry_config(root: Path) -> RegistryConfig:
    config_path = root / "data" / "tool_registry.toml"
    if not config_path.exists():
        return RegistryConfig()
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"  Warning: failed to read {config_path}: {exc}", file=sys.stderr)
        return RegistryConfig()
    return RegistryConfig(
        categories={str(k): str(v) for k, v in data.get("categories", {}).items()},
        package_categories={str(k): str(v) for k, v in data.get("package_categories", {}).items()},
    )


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


class ToolType(StrEnum):
    CONSOLE_SCRIPT = "console_script"
    MODULE_ENTRY = "module_entry"
    STREAMLIT = "streamlit"
    SCRIPT = "script"
    ROOT_SCRIPT = "root_script"


TOOL_TYPE_PRIORITY: dict[ToolType, int] = {
    ToolType.CONSOLE_SCRIPT: 0,
    ToolType.MODULE_ENTRY: 1,
    ToolType.STREAMLIT: 2,
    ToolType.SCRIPT: 3,
    ToolType.ROOT_SCRIPT: 4,
}


@dataclass
class Subcommand:
    name: str
    description: str


@dataclass
class ToolEntry:
    name: str
    location: str
    command: str
    description: str
    category: str
    tool_type: ToolType
    internal: bool = False
    subcommands: list[Subcommand] = field(default_factory=list)

    @property
    def priority(self) -> int:
        return TOOL_TYPE_PRIORITY.get(self.tool_type, 99)


# ---------------------------------------------------------------------------
# Category normalization
# ---------------------------------------------------------------------------


def normalize_category(raw: str, config: RegistryConfig) -> str:
    return config.categories.get(raw.lower(), raw.replace("_", " ").title())


def _infer_console_script_category(module_path: str, config: RegistryConfig) -> str:
    parts = module_path.split(".")
    if len(parts) > 1:
        subpkg = parts[1]
        return config.package_categories.get(subpkg, normalize_category(subpkg, config))
    return "General"


# ---------------------------------------------------------------------------
# Description extraction helpers
# ---------------------------------------------------------------------------


def _read_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def extract_aboutme(path: Path) -> str | None:
    text = _read_file(path)
    if not text:
        return None
    lines = text.splitlines()[:10]
    aboutme_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        for prefix in (_ABOUTME_HASH_PREFIX, _ABOUTME_PREFIX):
            if stripped.startswith(prefix):
                aboutme_lines.append(stripped[len(prefix):].strip())
                break
    return " — ".join(aboutme_lines) if aboutme_lines else None


def extract_module_docstring(path: Path) -> str | None:
    text = _read_file(path)
    if not text:
        return None
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return None
    doc = ast.get_docstring(tree)
    if not doc:
        return None
    for line in doc.strip().splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("ABOUTME"):
            return stripped
    return None


def extract_argparse_description(path: Path) -> str | None:
    text = _read_file(path)
    if not text:
        return None
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else (func.attr if isinstance(func, ast.Attribute) else None)
        if name != "ArgumentParser":
            continue
        for kw in node.keywords:
            if kw.arg == "description" and isinstance(kw.value, ast.Constant):
                val = kw.value.value
                if isinstance(val, str) and val.strip():
                    return val.strip()
    return None


def extract_click_group_docstring(path: Path) -> str | None:
    text = _read_file(path)
    if not text:
        return None
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            dec_str = ast.dump(dec)
            if "group" in dec_str or "command" in dec_str:
                doc = ast.get_docstring(node)
                if doc:
                    return doc.strip().splitlines()[0].strip()
    return None


def extract_description(path: Path) -> str:
    for extractor in (
        extract_aboutme,
        extract_module_docstring,
        extract_argparse_description,
        extract_click_group_docstring,
    ):
        result = extractor(path)
        if result:
            return result
    return "(no description found)"


# ---------------------------------------------------------------------------
# CLI detection
# ---------------------------------------------------------------------------


def _has_main_guard(text: str) -> bool:
    return bool(re.search(r"""if\s+__name__\s*==\s*['"]__main__['"]""", text))


def _imports_module(text: str, module: str) -> bool:
    return bool(re.search(rf"(?:^|\s)import\s+{module}|from\s+{module}\s+import", text, re.MULTILINE))


def is_cli_tool(path: Path) -> bool:
    text = _read_file(path)
    if not text:
        return False
    if _ABOUTME_PREFIX in text[:500]:
        return True
    if _has_main_guard(text):
        return True
    return _imports_module(text, "argparse") or _imports_module(text, "click")


# ---------------------------------------------------------------------------
# Skip rules
# ---------------------------------------------------------------------------

_SKIP_DIRS = (".venv", "site-packages", "node_modules", ".conda", "__pycache__")


def _should_skip(rel_str: str) -> bool:
    return any(skip in rel_str for skip in _SKIP_DIRS)


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------


def tracked_python_files() -> list[Path]:
    """Every tracked ``.py`` file, relative to the project root, in path order.

    A git that cannot answer raises: an empty registry would read as a repo with
    no tools.
    """
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--", f"*{_PY_EXT}"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"git could not list the tracked files of {PROJECT_ROOT}: {exc}") from exc
    # A path is listed once per stage while a merge is unresolved.
    paths = sorted({Path(name) for name in listed.split("\0") if name})
    return [path for path in paths if not _should_skip(str(path)) and (PROJECT_ROOT / path).is_file()]


# ---------------------------------------------------------------------------
# Subcommand discovery (runtime --help parsing)
# ---------------------------------------------------------------------------

_CLICK_COMMANDS_HEADER = re.compile(r"^Commands:\s*$")
_CLICK_COMMAND_LINE = re.compile(r"^\s{2,}(\S+)(?:\s{2,}(.*))?$")
_ARGPARSE_SUBPARSERS_BLOCK = re.compile(r"^\s{2,}\{([^}]+)\}\s*$", re.MULTILINE)
# argparse ends its usage with the group's heading and `` ...``. Other arguments can come
# before the dots too, but no commands are listed beneath those.
_ARGPARSE_GROUP_USAGE = re.compile(r"(\{[^{}]+\}|\S+) \.\.\.$")
_ARGPARSE_COMMAND_LINE = re.compile(r"^ {4}(\S+)(?: \(([^)]*)\))?(?:\s{2,}(.*))?$")
_USAGE_PARAGRAPH = re.compile(r"^[ \t]*usage:.*(?:\n[ \t]*\S.*)*", re.IGNORECASE | re.MULTILINE)

# Click prints this usage tail only for a group, which must list its commands.
_CLICK_GROUP_USAGE = re.compile(r"\bCOMMAND1? \[ARGS\]\.\.\.")


class SubcommandDiscoveryError(Exception):
    """A declared console script's subcommands could not be read."""

    def __init__(self, command_name: str, reason: str) -> None:
        super().__init__(f"console script {command_name!r}: {reason}")


def parse_click_commands(help_text: str) -> list[Subcommand]:
    """Parse the ``Commands:`` block from Click ``--help`` output.

    Click prints:
        Commands:
          alpha   Do alpha.
          beta    Do beta.

    Some commands span multiple lines when their summary wraps; the wrap line
    starts with more leading whitespace than the command itself. We treat
    indented-but-not-command-shaped lines as wraps of the prior entry.
    """
    lines = help_text.splitlines()
    in_commands = False
    out: list[Subcommand] = []
    last: Subcommand | None = None
    for raw in lines:
        if _CLICK_COMMANDS_HEADER.match(raw):
            in_commands = True
            continue
        if not in_commands:
            continue
        if not raw.strip():
            if out:
                break
            continue
        match = _CLICK_COMMAND_LINE.match(raw)
        if match and not raw.startswith("    "):
            name, desc = match.group(1), (match.group(2) or "").strip()
            last = Subcommand(name=name, description=desc)
            out.append(last)
        elif last is not None and raw.startswith("    "):
            last.description = (last.description + " " + raw.strip()).strip()
        else:
            break
    return out


def _usage(help_text: str) -> str:
    """The usage paragraph on one line, however the formatter wrapped or indented it."""
    match = _USAGE_PARAGRAPH.search(help_text)
    return " ".join(match.group(0).split()) if match else ""


def _argparse_heading(help_text: str) -> tuple[str, bool]:
    """The line that heads the subparser group, and whether the usage confirms it is one.

    Unconfirmed, a ``{red,blue}`` heading may be a positional's ``choices``.
    """
    in_usage = _ARGPARSE_GROUP_USAGE.search(_usage(help_text))
    if in_usage:
        return in_usage.group(1), True
    block = _ARGPARSE_SUBPARSERS_BLOCK.search(help_text)
    return (block.group(0).strip() if block else ""), False


def parse_argparse_subcommands(help_text: str) -> list[Subcommand]:
    """Parse argparse subparsers from ``--help`` output.

    argparse prints:
        usage: tool [-h] {alpha,beta,b,gamma} ...

        positional arguments:
          {alpha,beta,b,gamma}
            alpha     Do alpha.
            beta (b)  Do beta.

    A command declared without ``help=`` (gamma) is named only in the braces, and is
    listed without a description. An alias (b) is not listed. When a ``metavar``
    replaces the braces, only the commands with a line of their own can be read.
    """
    heading, confirmed = _argparse_heading(help_text)
    if not heading:
        return []
    names = [name.strip() for name in heading[1:-1].split(",")] if heading.startswith("{") else []
    described: dict[str, str] = {}
    aliases: set[str] = set()
    in_group = False
    for raw in help_text.splitlines():
        if not in_group:
            in_group = raw.startswith("  ") and f"{raw.strip()}  ".startswith(f"{heading}  ")
            continue
        if raw.strip() and not raw.startswith("    "):
            break
        match = _ARGPARSE_COMMAND_LINE.match(raw)
        if match and (not names or match.group(1) in names):
            described.setdefault(match.group(1), (match.group(3) or "").strip())
            aliases.update((match.group(2) or "").split(", "))
    listed = [name for name in (names if names and confirmed else described) if name not in aliases]
    return [Subcommand(name=name, description=described.get(name, "")) for name in listed]


def _resolve_command(command_name: str, bin_dir: Path, search_path: str | None) -> str:
    """Find ``command_name`` in ``bin_dir`` first, then on ``search_path`` (None: PATH)."""
    found = shutil.which(command_name, path=str(bin_dir)) or shutil.which(command_name, path=search_path)
    if not found:
        raise SubcommandDiscoveryError(
            command_name, f"not found in {bin_dir} or on PATH; is the project installed?"
        )
    return found


def _run_help(command_name: str, executable: str, timeout: float) -> str:
    """What ``<executable> --help`` prints, or the reason it could not be read."""
    try:
        result = subprocess.run(
            [executable, _HELP_FLAG], capture_output=True, text=True, timeout=timeout, check=False
        )
    except OSError as exc:
        raise SubcommandDiscoveryError(command_name, f"could not run {executable}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise SubcommandDiscoveryError(command_name, f"{_HELP_FLAG} timed out after {timeout}s") from exc
    if result.returncode != 0:
        raise SubcommandDiscoveryError(
            command_name, f"{_HELP_FLAG} exited {result.returncode}: {result.stderr.strip()[-500:]}"
        )
    return (result.stdout or "") + "\n" + (result.stderr or "")


def discover_subcommands(
    command_name: str,
    *,
    bin_dir: Path | None = None,
    search_path: str | None = None,
    timeout: float = _HELP_TIMEOUT_SECONDS,
) -> list[Subcommand]:
    """Invoke ``<command> --help`` and parse its subcommands.

    ``bin_dir`` defaults to the running interpreter's ``bin``, symlinks unresolved: a
    venv's ``python`` is a link to the base interpreter, whose directory holds none of
    the project's scripts. What could not be looked at raises
    :class:`SubcommandDiscoveryError`. An empty list means a script that ran and shows
    no group, with two shapes its help cannot tell apart from that: an argparse group
    with a ``metavar`` and no ``help=`` on any command, which prints like a positional
    before a REMAINDER argument, and a Click group with a ``subcommand_metavar`` of its
    own whose commands do not parse.
    """
    executable = _resolve_command(command_name, bin_dir or Path(sys.executable).parent, search_path)
    output = _run_help(command_name, executable, timeout)
    subs = parse_click_commands(output) or parse_argparse_subcommands(output)
    if not subs and _CLICK_GROUP_USAGE.search(_usage(output)):
        raise SubcommandDiscoveryError(
            command_name, f"is a Click group but {_HELP_FLAG} listed no parseable commands"
        )
    return subs


# ---------------------------------------------------------------------------
# Collectors
# ---------------------------------------------------------------------------


def _resolve_console_script_path(module_path: str) -> tuple[Path, Path]:
    """Resolve a dotted module path to (relative, absolute) source paths.

    Tries module form ``src/<a/b>.py`` first, then package form
    ``src/<a/b>/__init__.py``, then flat layout. Returns the best candidate
    even if missing — the caller surfaces ``(module not found)`` via the
    ``file_abs.exists()`` check.
    """
    parts = module_path.split(".")
    for layout_root in (Path("src"), Path()):
        module_rel = layout_root / Path(*parts).with_suffix(".py")
        module_abs = PROJECT_ROOT / module_rel
        if module_abs.exists():
            return module_abs, module_rel
        pkg_rel = layout_root / Path(*parts) / "__init__.py"
        pkg_abs = PROJECT_ROOT / pkg_rel
        if pkg_abs.exists():
            return pkg_abs, pkg_rel
    fallback_rel = Path("src") / Path(*parts).with_suffix(".py")
    return PROJECT_ROOT / fallback_rel, fallback_rel


def collect_console_scripts(
    config: RegistryConfig,
    discover: Callable[[str], list[Subcommand]] = discover_subcommands,
) -> list[ToolEntry]:
    toml_path = PROJECT_ROOT / "pyproject.toml"
    if not toml_path.exists():
        return []
    with open(toml_path, "rb") as f:
        data = tomllib.load(f)
    scripts = data.get("project", {}).get("scripts", {})
    entries: list[ToolEntry] = []
    for cmd_name, entry_point in scripts.items():
        module_path = entry_point.split(":")[0]
        file_abs, file_rel = _resolve_console_script_path(module_path)
        desc = extract_description(file_abs) if file_abs.exists() else "(module not found)"
        entries.append(
            ToolEntry(
                name=cmd_name,
                location=str(file_rel).replace("\\", "/"),
                command=cmd_name,
                description=desc,
                category=_infer_console_script_category(module_path, config),
                tool_type=ToolType.CONSOLE_SCRIPT,
                subcommands=discover(cmd_name),
            )
        )
    return entries


def _classify_script_entry(py_file: Path, rel: Path, config: RegistryConfig) -> tuple[str, str, bool]:
    parts = rel.parts
    if len(parts) >= 2 and parts[0] == _SCRIPTS_DIR_NAME:
        raw_cat = parts[1]
        if raw_cat.endswith(_PY_EXT):
            raw_cat = _DEFAULT_CATEGORY
    else:
        raw_cat = _DEFAULT_CATEGORY
    internal = py_file.name.startswith("_")
    if internal:
        name = f"_{py_file.stem.lstrip('_')}"
    else:
        name = py_file.stem.lstrip("_").replace("_", " ").title()
    return name, normalize_category(raw_cat, config), internal


def collect_scripts_dir(config: RegistryConfig) -> list[ToolEntry]:
    entries: list[ToolEntry] = []
    for rel in tracked_python_files():
        py_file = PROJECT_ROOT / rel
        if rel.parts[0] != _SCRIPTS_DIR_NAME or rel.name.startswith("__") or not is_cli_tool(py_file):
            continue
        rel_posix = str(rel).replace("\\", "/")
        name, category, internal = _classify_script_entry(py_file, rel, config)
        entries.append(
            ToolEntry(
                name=name,
                location=rel_posix,
                command=f"python {rel_posix}",
                description=extract_description(py_file),
                category=category,
                tool_type=ToolType.SCRIPT,
                internal=internal,
            )
        )
    return entries


def collect_module_entries(config: RegistryConfig) -> list[ToolEntry]:
    entries: list[ToolEntry] = []
    for rel in tracked_python_files():
        if rel.name != _MAIN_MODULE:
            continue
        main_file = PROJECT_ROOT / rel
        rel_str = str(rel).replace("\\", "/")
        module_dir = main_file.parent
        module_name = str(module_dir.relative_to(PROJECT_ROOT)).replace("\\", ".").replace("/", ".")
        desc = extract_description(main_file)
        top_dir = rel.parts[0] if len(rel.parts) > 1 else _DEFAULT_CATEGORY
        category = normalize_category(top_dir.replace("_", " "), config)
        entries.append(
            ToolEntry(
                name=f"python -m {module_name}",
                location=rel_str,
                command=f"python -m {module_name}",
                description=desc,
                category=category,
                tool_type=ToolType.MODULE_ENTRY,
            )
        )
    return entries


def _streamlit_category(rel: Path, config: RegistryConfig) -> str:
    top_dir = rel.parts[0] if len(rel.parts) > 1 else _DEFAULT_CATEGORY
    if top_dir.endswith(_PY_EXT):
        return "Dashboard"
    return normalize_category(top_dir.replace("_", " "), config)


def collect_streamlit_apps(config: RegistryConfig) -> list[ToolEntry]:
    entries: list[ToolEntry] = []
    for rel in tracked_python_files():
        py_file = PROJECT_ROOT / rel
        rel_str = str(rel).replace("\\", "/")
        text = _read_file(py_file)
        if not _imports_module(text, "streamlit"):
            continue
        entries.append(
            ToolEntry(
                name=py_file.stem,
                location=rel_str,
                command=f"streamlit run {rel_str}",
                description=extract_description(py_file),
                category=_streamlit_category(rel, config),
                tool_type=ToolType.STREAMLIT,
            )
        )
    return entries


def collect_root_scripts(_config: RegistryConfig) -> list[ToolEntry]:
    entries: list[ToolEntry] = []
    for rel in tracked_python_files():
        py_file = PROJECT_ROOT / rel
        if len(rel.parts) > 1 or rel.name.startswith(("__", ".")):
            continue
        text = _read_file(py_file)
        if not text:
            continue
        if _ABOUTME_PREFIX not in text[:500] and not _has_main_guard(text):
            continue
        entries.append(
            ToolEntry(
                name=py_file.stem,
                location=py_file.name,
                command=f"python {py_file.name}",
                description=extract_description(py_file),
                category="Root",
                tool_type=ToolType.ROOT_SCRIPT,
            )
        )
    return entries


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------


def deduplicate(entries: list[ToolEntry]) -> list[ToolEntry]:
    by_location: dict[str, ToolEntry] = {}
    for entry in entries:
        loc = entry.location
        if loc not in by_location or entry.priority < by_location[loc].priority:
            by_location[loc] = entry
    return list(by_location.values())


# ---------------------------------------------------------------------------
# Markdown renderer
# ---------------------------------------------------------------------------


def _group_entries(entries: list[ToolEntry]) -> tuple[list[ToolEntry], dict[str, list[ToolEntry]]]:
    console = sorted(
        [e for e in entries if e.tool_type == ToolType.CONSOLE_SCRIPT],
        key=lambda e: e.name,
    )
    categories: dict[str, list[ToolEntry]] = {}
    for entry in entries:
        if entry.tool_type == ToolType.CONSOLE_SCRIPT:
            continue
        categories.setdefault(entry.category, []).append(entry)
    for cat in categories:
        categories[cat].sort(key=lambda e: (e.internal, e.name.lower()))
    return console, categories


def _render_header() -> list[str]:
    return [
        "# Tool Registry",
        "",
        "> Auto-generated by `scripts/tools/generate_tool_registry.py`; do not edit by hand.",
        *_md_section_separator(),
    ]


def _render_toc(console: list[ToolEntry], sorted_cats: list[str]) -> list[str]:
    lines = ["## Table of Contents", ""]
    if console:
        lines.append("- [Console Scripts (installed CLI commands)](#console-scripts-installed-cli-commands)")
        if any(e.subcommands for e in console):
            lines.append("- [Console Script Subcommands](#console-script-subcommands)")
    for cat in sorted_cats:
        anchor = cat.lower().replace(" ", "-").replace("/", "").replace("(", "").replace(")", "")
        lines.append(f"- [{cat}](#{anchor})")
    lines += _md_section_separator()
    return lines


def _render_console_scripts_section(console: list[ToolEntry]) -> list[str]:
    if not console:
        return []
    lines = [
        "## Console Scripts (installed CLI commands)",
        "",
        "Installed via `pip install -e .` — available as shell commands after activation.",
        "",
        _md_row(("Command", "Module", "Description", "Subcommands")),
        _md_divider_row(4),
    ]
    for e in console:
        sub_summary = ", ".join(sorted(s.name for s in e.subcommands)) if e.subcommands else "—"
        lines.append(_md_row((f"`{e.command}`", f"`{e.location}`", e.description, sub_summary)))
    lines += _md_section_separator()
    return lines


def _render_subcommands_section(console: list[ToolEntry]) -> list[str]:
    with_subs = [e for e in console if e.subcommands]
    if not with_subs:
        return []
    lines = ["## Console Script Subcommands", ""]
    for e in with_subs:
        lines.append(f"### `{e.command}`")
        lines.append("")
        lines.append(_md_row(("Subcommand", "Description")))
        lines.append(_md_divider_row(2))
        for sub in sorted(e.subcommands, key=lambda s: s.name):
            desc = sub.description or "—"
            lines.append(_md_row((f"`{e.command} {sub.name}`", desc)))
        lines.append("")
    lines += [_MD_RULE, ""]
    return lines


def _render_category_section(category: str, entries: list[ToolEntry]) -> list[str]:
    lines = [
        f"## {category}",
        "",
        _md_row(("Name", "Location", "Command", "Description")),
        _md_divider_row(4),
    ]
    for e in entries:
        name_display = f"_{e.name}_" if e.internal else e.name
        lines.append(_md_row((name_display, f"`{e.location}`", f"`{e.command}`", e.description)))
    lines += _md_section_separator()
    return lines


def render_markdown(entries: list[ToolEntry]) -> str:
    console, categories = _group_entries(entries)
    sorted_cats = sorted(categories.keys())

    lines: list[str] = []
    lines.extend(_render_header())
    lines.extend(_render_toc(console, sorted_cats))
    lines.extend(_render_console_scripts_section(console))
    lines.extend(_render_subcommands_section(console))
    for cat in sorted_cats:
        lines.extend(_render_category_section(cat, categories[cat]))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _run_collectors(config: RegistryConfig) -> list[ToolEntry]:
    collectors = [
        ("console scripts (pyproject.toml)", collect_console_scripts),
        ("scripts/ directory", collect_scripts_dir),
        ("module entry points (__main__.py)", collect_module_entries),
        ("Streamlit apps", collect_streamlit_apps),
        ("root-level scripts", collect_root_scripts),
    ]
    all_entries: list[ToolEntry] = []
    for label, collector in collectors:
        try:
            found = collector(config)
            print(f"  {label}: {len(found)} found")
            all_entries.extend(found)
        except (OSError, ValueError, ImportError, SyntaxError) as exc:
            print(f"  {label}: ERROR — {exc}", file=sys.stderr)
    return all_entries


def build_entries() -> list[ToolEntry]:
    """Every tool in the project, one entry per file."""
    config = load_registry_config(PROJECT_ROOT)
    all_entries = _run_collectors(config)
    before = len(all_entries)
    all_entries = deduplicate(all_entries)
    deduped = before - len(all_entries)
    if deduped:
        print(f"  Deduplicated: {deduped} duplicates removed")
    return all_entries


def main() -> None:
    print("Scanning codebase for tools...")
    try:
        all_entries = build_entries()
    except SubcommandDiscoveryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print("  tool registry NOT written: it would drop this script's subcommands.", file=sys.stderr)
        sys.exit(_DISCOVERY_FAILED_EXIT)
    out_path = PROJECT_ROOT / "data" / "tool_registry.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_markdown(all_entries), encoding="utf-8")
    print(f"\nWrote {out_path.relative_to(PROJECT_ROOT)} ({len(all_entries)} tools)")


if __name__ == "__main__":
    main()
