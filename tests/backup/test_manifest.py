# ABOUTME: Tests for the rebuild manifest — every entry captured, or none: a failed capture leaves no partial.
# ABOUTME: A fake root and a fake command runner stand in for the distro; nothing reads the real /etc.

"""The manifest is what a fresh distro is rebuilt from, so a partial one is worse than none.

Each fixture builds a small root under ``tmp_path`` (``etc/os-release``,
``etc/wsl.conf``, apt sources and keyrings) and answers the three commands with
a fake runner, so the tests run the same on a box without dpkg or systemd.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from oversteward.backup.home import RunResult
from oversteward.backup.manifest import (
    COMMANDS,
    ENTRIES,
    REQUIRED_FILES,
    ManifestFailed,
    capture,
)

OUTPUTS = {
    "dpkg": "bash\t\t\t\t\tinstall\ncoreutils\t\t\t\tinstall\n",
    "apt-mark": "bash\ncoreutils\n",
    "systemctl": "ssh.service enabled enabled\ndocker.service enabled enabled\n",
}


class FakeRunner:
    """Answers each manifest command by its program name; records every call."""

    def __init__(self, overrides: dict[str, RunResult] | None = None):
        self.calls: list[list[str]] = []
        self.overrides = overrides or {}

    def __call__(self, argv: Sequence[str]) -> RunResult:
        argv = list(argv)
        self.calls.append(argv)
        if argv[0] in self.overrides:
            return self.overrides[argv[0]]
        return RunResult(0, OUTPUTS[argv[0]], "")


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    etc = root / "etc"
    (etc / "apt" / "sources.list.d").mkdir(parents=True, exist_ok=True)
    (etc / "apt" / "trusted.gpg.d").mkdir(exist_ok=True)
    (etc / "os-release").write_text('NAME="Ubuntu"\nVERSION_ID="24.04"\n')
    (etc / "wsl.conf").write_text("[boot]\nsystemd=true\n")
    (etc / "apt" / "sources.list.d" / "ubuntu.sources").write_text("Types: deb\n")
    (etc / "apt" / "trusted.gpg.d" / "ubuntu.gpg").write_bytes(b"\x99key")
    keyrings = root / "usr" / "share" / "keyrings"
    keyrings.mkdir(parents=True, exist_ok=True)
    (keyrings / "nodesource.gpg").write_bytes(b"\x99node")
    return root


def _target(tmp_path: Path) -> Path:
    return tmp_path / "home" / ".local" / "state" / "oversteward" / "rebuild-manifest"


def _capture(tmp_path: Path, runner: FakeRunner | None = None, root: Path | None = None) -> Path:
    target = _target(tmp_path)
    capture(target, runner or FakeRunner(), root=root or _root(tmp_path))
    return target


class TestCompleteCapture:
    def test_every_entry_is_written(self, tmp_path):
        target = _capture(tmp_path)
        written = {path.name: "dir" if path.is_dir() else "file" for path in target.iterdir()}
        assert {name: kind for name, kind in written.items() if name in ENTRIES} == ENTRIES
        assert set(written) - set(ENTRIES) == {"usr-share-keyrings"}

    def test_each_command_output_is_stored_verbatim(self, tmp_path):
        target = _capture(tmp_path)
        for name, argv in COMMANDS:
            assert (target / name).read_text() == OUTPUTS[argv[0]]

    def test_the_commands_are_the_ones_the_issue_names(self):
        assert [argv for _name, argv in COMMANDS] == [
            ("dpkg", "--get-selections"),
            ("apt-mark", "showmanual"),
            ("systemctl", "list-unit-files", "--state=enabled", "--no-pager", "--no-legend"),
        ]

    def test_os_release_and_wsl_conf_are_copied(self, tmp_path):
        root = _root(tmp_path)
        target = _capture(tmp_path, root=root)
        assert (target / "os-release").read_text() == (root / "etc/os-release").read_text()
        assert (target / "wsl.conf").read_text() == "[boot]\nsystemd=true\n"

    def test_apt_sources_and_every_keyring_are_copied(self, tmp_path):
        target = _capture(tmp_path)
        assert (target / "apt" / "sources.list.d" / "ubuntu.sources").read_text() == "Types: deb\n"
        assert (target / "apt" / "trusted.gpg.d" / "ubuntu.gpg").read_bytes() == b"\x99key"
        assert (target / "usr-share-keyrings" / "nodesource.gpg").read_bytes() == b"\x99node"

    def test_a_flat_sources_list_alone_is_enough(self, tmp_path):
        root = _root(tmp_path)
        (root / "etc/apt/sources.list.d/ubuntu.sources").unlink()
        (root / "etc/apt/sources.list").write_text("deb http://archive.ubuntu.com/ubuntu noble main\n")
        target = _capture(tmp_path, root=root)
        assert (target / "apt" / "sources.list").read_text().startswith("deb ")

    def test_a_symlinked_os_release_is_copied_as_its_content(self, tmp_path):
        # Ubuntu's /etc/os-release is a link to ../usr/lib/os-release.
        root = _root(tmp_path)
        lib = root / "usr" / "lib"
        lib.mkdir(parents=True)
        (lib / "os-release").write_text('NAME="Linked"\n')
        (root / "etc/os-release").unlink()
        (root / "etc/os-release").symlink_to("../usr/lib/os-release")
        target = _capture(tmp_path, root=root)
        assert not (target / "os-release").is_symlink()
        assert (target / "os-release").read_text() == 'NAME="Linked"\n'

    def test_a_second_capture_replaces_the_first(self, tmp_path):
        target = _capture(tmp_path)
        (target / "stale-entry").write_text("left by an older capture")
        _capture(tmp_path)
        assert not (target / "stale-entry").exists()

    def test_a_partial_left_by_a_crashed_run_is_cleared(self, tmp_path):
        target = _target(tmp_path)
        partial = target.with_name(f"{target.name}.partial")
        partial.mkdir(parents=True)
        (partial / "debris").write_text("x")
        _capture(tmp_path)
        assert not partial.exists()
        assert not (target / "debris").exists()


def _assert_failed_cleanly(target: Path, previous: dict[str, str] | None = None) -> None:
    partial = target.with_name(f"{target.name}.partial")
    assert not partial.exists(), "a failed capture left its partial behind"
    if previous is None:
        assert not target.exists(), "a failed capture produced a manifest"
    else:
        assert {p.name: p.read_text() for p in target.iterdir() if p.is_file()} == previous


class TestFailedCapture:
    @pytest.mark.parametrize("program", [argv[0] for _name, argv in COMMANDS])
    def test_a_command_that_fails_fails_the_capture(self, tmp_path, program):
        runner = FakeRunner({program: RunResult(2, "", "E: dpkg lock unreadable")})
        with pytest.raises(ManifestFailed, match=program) as failed:
            _capture(tmp_path, runner)
        assert "exited 2" in str(failed.value)
        _assert_failed_cleanly(_target(tmp_path))

    @pytest.mark.parametrize("program", [argv[0] for _name, argv in COMMANDS])
    def test_a_command_that_prints_nothing_fails_the_capture(self, tmp_path, program):
        runner = FakeRunner({program: RunResult(0, "  \n", "")})
        with pytest.raises(ManifestFailed, match="printed nothing"):
            _capture(tmp_path, runner)
        _assert_failed_cleanly(_target(tmp_path))

    @pytest.mark.parametrize("relative", [rel for rel, _name in REQUIRED_FILES])
    def test_a_missing_system_file_fails_the_capture(self, tmp_path, relative):
        root = _root(tmp_path)
        (root / relative).unlink()
        with pytest.raises(ManifestFailed, match=relative.split("/")[-1]):
            _capture(tmp_path, root=root)
        _assert_failed_cleanly(_target(tmp_path))

    def test_no_apt_source_at_all_fails_the_capture(self, tmp_path):
        root = _root(tmp_path)
        (root / "etc/apt/sources.list.d/ubuntu.sources").unlink()
        with pytest.raises(ManifestFailed, match="no apt source"):
            _capture(tmp_path, root=root)
        _assert_failed_cleanly(_target(tmp_path))

    def test_an_unreadable_keyring_fails_the_capture(self, tmp_path):
        if os.geteuid() == 0:
            pytest.skip("root reads mode-000 files; the unreadable case cannot be staged")
        root = _root(tmp_path)
        locked = root / "etc/apt/trusted.gpg.d/ubuntu.gpg"
        locked.chmod(0)
        try:
            with pytest.raises(ManifestFailed, match="trusted.gpg.d"):
                _capture(tmp_path, root=root)
        finally:
            locked.chmod(0o600)
        _assert_failed_cleanly(_target(tmp_path))

    def test_a_failed_capture_leaves_the_previous_manifest_untouched(self, tmp_path):
        target = _capture(tmp_path)
        previous = {p.name: p.read_text() for p in target.iterdir() if p.is_file()}
        runner = FakeRunner({"apt-mark": RunResult(100, "", "E: broken")})
        with pytest.raises(ManifestFailed):
            _capture(tmp_path, runner)
        _assert_failed_cleanly(target, previous)
