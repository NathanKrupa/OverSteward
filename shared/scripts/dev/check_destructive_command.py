#!/usr/bin/env python3
# ABOUTME: PreToolUse(Bash) guard — hard-deny hook evasion and gate kills by name; ask before destruction.
# ABOUTME: Canonical in OverSteward shared/scripts/dev/; deployed to <repo>/.claude/hooks/.
"""PreToolUse(Bash) guard for destructive, hook-evasion and kill-by-name commands.

Three decision classes, checked in the order 1, 3, 2:

1. **Hook-evasion / secret-staging (``deny`` — hard block).** Estate invariant
   I-3: an agent NEVER bypasses git hooks and NEVER blind-stages the tree.
   ``git ... --no-verify``, ``git ... --no-gpg-sign``, ``--admin`` (gh/git),
   ``core.hooksPath`` pointed at ``/dev/null`` or emptied, ``git add -A`` /
   ``git add .``, and staging a real secret file (``git add`` of
   ``.env*`` / ``*.pem`` / ``*.key`` / ``credentials*``). These are never
   legitimate for a dispatch agent, so they are hard-denied — NOT downgradable
   to an ask. This class is checked FIRST so a destructive-pattern match can
   never soften the decision to ``ask``. Placeholder dotenv files
   (``.env.example`` / ``.env.sample`` / ``.env.template`` / ``.env.dist``)
   carry no real values and are legitimately committed — they are carved out.
   A read of ``core.hooksPath`` is no evasion, and is left out of this class
   where the whole command consists of reads (``_only_reads``).

2. **Destructive-but-sometimes-legitimate (``ask`` — confirm gate).**
   Encodes the pattern table of ``shared/skills/careful.md``: file-system
   destruction (``rm`` of a tree that is not a build artifact, ``shred``/
   ``wipe``), hard-to-reverse git (force push, hard reset, ``clean -f``,
   ``branch -D``, whole-tree discard, rebase), destructive SQL
   (``DROP``/``TRUNCATE``/``DELETE`` without ``WHERE``, ``manage.py flush``),
   container/infra teardown (``docker system prune -a``, ``docker volume rm``,
   ``kubectl delete``), and package-management footguns (``pip install``
   outside a venv, ``npm install -g``).

3. **Stopping a gate by name (``deny``, OS#580).** ``pkill`` or ``killall`` of a
   gate or a test runner matches every worktree's on the machine, another
   agent's included, so it is denied and the message names the safe form:
   ``kill <pid>``, after the process's working directory is seen to be this
   worktree. It knows the names in ``_GATE_NAME`` and no others.

On a class-2 match the hook does NOT hard-deny — ``careful.md`` is a confirm
gate, not a wall. It emits an ``ask`` permission decision on stdout with a
structured risk explanation. Claude Code surfaces that as a confirmation prompt:
in an interactive session Nathan approves or rejects; in an autonomous/operator
context an unanswered ``ask`` blocks the command. Both match the intent.

``careful.md``'s Safe Exceptions (build-artifact deletes, a delete confined to
the session's own scratchpad, ``git stash``, ``git branch -d``, ``docker system
prune`` without ``-a``) pass through cleanly — exit 0, no prompt.

**Every class decides from lexed argv, not from the raw command string** (OS#402).
A command counts only where the shell would run it, and a flag counts only where
the shell would pass it. That fixes two opposite defects of the pattern scan it
replaces:

* Prose stopped being a command. A ``gh issue comment`` whose heredoc body
  merely *documents* a dangerous command produced a hard ``deny`` an operator
  could not approve past — the body is one argument token after lexing.
* A quoted flag started being a flag. ``git commit -m msg "--no-verify"`` and
  a force-delete whose flags are quoted are real invocations the raw scan read
  as text and let through. Masking quoted regions — the cheap fix for the
  first defect — would have deepened this one, which is why it was not taken.

Lexing is stricter in two further ways. A leading wrapper (``env``,
``command``, ``exec``, ``sudo``, ``nohup``, ``time``) is stripped, so
``env git commit --no-verify`` is the ``git`` invocation it really is. And the
script argument of ``sh -c`` / ``bash -c`` is analysed as a command in its own
right, so quoted text that the shell *will* execute is not mistaken for the
inert quoted text this rewrite deliberately stands down on.

Text with an unbalanced quote cannot be lexed. That is text no shell would run
either, but the safe direction for a guard is to evaluate it rather than wave
it through, so the quote characters are dropped and the result lexed again —
the stricter reading, in which anything hidden by the broken quoting is read as
a command.

Decision logic is split into pure functions so it is unit-tested without a
shell. This is an estate-canonical byte-copy (ratchet treaty): improve here and
redeploy; never edit the ``.claude/hooks/`` copy in isolation.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import string
import sys
from collections import Counter
from collections.abc import Callable, Mapping

# ---------------------------------------------------------------------------
# Shell lexing — a command counts only where the shell would run it.
#
# DUPLICATE — every guard in ``tests/dev/test_hook_lexer_drift.py``'s
# ``_HOOKS``, this one among them, carries a byte-identical copy of this lexer
# (``_SEPARATORS``, ``_BACKTICK``, ``_ASSIGNMENT``, ``_ShellLexer`` and every
# member below, through ``_invocations``); ``guard_gate_pipe.py`` and ``guard_endless_substitution.py``
# carry ``_ShellLexer`` too. It is NOT shared: each hook is a standalone
# byte-copy deployed into other repos' ``.claude/hooks/``, where a sibling
# import would not resolve. A change here must be made in every copy —
# ``tests/dev/test_hook_lexer_drift.py`` notices when one drifts.
# ---------------------------------------------------------------------------

# Tokens that end one simple command and start the next, so the token after
# them sits in command position. Grouping and substitution parens count.
_SEPARATORS = frozenset({";", ";;", "&", "&&", "|", "||", "|&", "(", ")", "{", "}"})

# A backtick opens or closes a command substitution, so it ends one simple
# command and starts another exactly as ``;`` does. Unlike the separators
# above it never arrives as a token of its own: it is not shell punctuation to
# the lexer, so ``rm -rf x`` in backticks lexes as ["`rm", "-rf", "x`"] and the
# split has to be made on the token's own text.
_BACKTICK = "`"

# A leading ``VAR=value`` on a command sets that command's environment; it does
# not displace the command position, so a run of them is skipped over.
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")


# The shell's comment rule. A hash starts a comment only where a word could
# start: between tokens, outside quotes. Inside a word (``a#b``, ``$#``, a URL
# fragment) it is part of that word, and the shell runs the rest of the line.
# ``shlex`` consults ``commenters`` both between tokens and inside a word, never
# inside quotes, so the hash is offered only in its between-tokens state.
# ``shlex.__init__`` assigns ``commenters``; the setter discards that value.
# Identical in every Bash guard that lexes with ``shlex``:
# ``tests/dev/test_hook_lexer_drift.py`` compares the copies.
class _ShellLexer(shlex.shlex):
    @property
    def commenters(self) -> str:
        return "#" if self.state == " " else ""

    @commenters.setter
    def commenters(self, value: str) -> None:
        pass


# The nest-true text. Inside a double-quoted string the shell opens a fresh
# quoting context in ``$( )``, backticks and ``${ }``, but ``_ShellLexer``
# toggles on every double quote and so closes the outer string at the first
# inner one. ``_nest_true`` gives the text back with each double quote inside
# such a nested region preceded by an odd run of backslashes: the unchanged
# lexer reads that as a literal quote and stays in its double-quote state to
# the real closing quote. It vouches only for text it walked to the end with
# the constructs it models, every context closed, and returns None for the
# rest. Text with no nested quote comes back unchanged. Identical in every
# Bash guard that lexes with ``shlex``: ``tests/dev/test_hook_lexer_drift.py``
# compares the copies.
_NEST_WORD_BREAKS = " \t\n;&|()<>"
_NEST_DELIMITER = re.compile(r"[\w.-]+")
_NEST_MAX_DEPTH = 64


class _Unmodelled(Exception):
    """A construct the nest-true scanner does not model, or a context left open."""


class _NestScanner:
    """One walk over ``text``, building its nest-true form in ``out``.

    ``nested`` is True inside a substitution or expansion that sits in a
    double-quoted string, where every double quote read is escaped. A heredoc
    waits in ``heredocs`` for the line end of the code frame that named it.
    """

    def __init__(self, text: str) -> None:
        self.text, self.i, self.out = text, 0, []
        self.depth = self.frames = self.heredoc_frame = 0
        self.heredocs: list[tuple[str, bool]] = []

    def peek(self, offset: int = 0) -> str:
        return self.text[self.i + offset : self.i + offset + 1]

    def take(self, count: int = 1) -> None:
        self.out.append(self.text[self.i : self.i + count])
        self.i += count

    def data(self, nested: bool) -> None:
        """One character, a double quote escaped when ``nested`` and not already."""
        if nested and self.peek() == '"':
            run = 0
            while self.text[self.i - run - 1 : self.i - run] == "\\":
                run += 1
            if run % 2 == 0:
                self.out.append("\\")
        self.take()

    def quoted(self, nested: bool) -> None:
        """One character inside quotes or an expansion, which must not end there."""
        if not self.peek():
            raise _Unmodelled("unclosed")
        if self.peek() == "\n" and self.heredocs:
            raise _Unmodelled("heredoc-placement")
        self.data(nested)

    def enter(self) -> int:
        self.depth += 1
        self.frames += 1
        if self.depth > _NEST_MAX_DEPTH:
            raise _Unmodelled("depth")
        return self.frames

    def code(self, nested: bool, closing: bool) -> None:
        """Shell code, to the ``)`` closing its ``$(`` or, without ``closing``, to the end."""
        frame = self.enter()
        parens, word_start = 0, True
        while self.peek() and not (closing and self.peek() == ")" and not parens):
            char, start, word_start = self.peek(), word_start, False
            if char == "\\":
                word_start = start if self.peek(1) == "\n" else False
                self.take(2)
            elif char == "'":
                self.single(nested)
            elif char == '"':
                self.double(nested)
            elif char == "`":
                self.backtick(nested)
            elif char == "$":
                self.dollar(nested, False)
            elif self.text.startswith("<<", self.i):
                self.heredoc(nested, frame)
            elif char in "<>" and self.peek(1) == "(":
                raise _Unmodelled("process-substitution")
            elif start and char == "#":
                while self.peek() not in ("", "\n"):
                    self.data(nested)
            elif closing and start and self.text.startswith("case", self.i) and (
                self.peek(4) in _NEST_WORD_BREAKS
            ):
                raise _Unmodelled("case")
            elif char == "\n" and self.heredocs:
                if self.heredoc_frame != frame:
                    raise _Unmodelled("heredoc-placement")
                self.take()
                self.bodies(nested)
                word_start = True
            else:
                if closing and char in "()":
                    parens += 1 if char == "(" else -1
                self.take()
                word_start = char in _NEST_WORD_BREAKS
        if closing:
            if not self.peek():
                raise _Unmodelled("unclosed")
            self.take()
        elif self.heredocs:
            raise _Unmodelled("heredoc-placement")
        self.depth -= 1

    def single(self, nested: bool) -> None:
        self.take()
        while self.peek() != "'":
            self.quoted(nested)
        self.take()

    def double(self, nested: bool) -> None:
        """A double-quoted string; what it holds is nested, its own quotes only if it is."""
        self.enter()
        self.data(nested)
        while self.peek() != '"':
            char = self.peek()
            if char == "\\":
                self.take(2)
            elif char == "`":
                self.backtick(True)
            elif char == "$":
                self.dollar(True, True)
            else:
                self.quoted(nested)
        self.data(nested)
        self.depth -= 1

    def dollar(self, nested: bool, in_double: bool) -> None:
        after = self.peek(1)
        if after == "(" and self.peek(2) != "(":
            self.take(2)
            self.code(nested, True)
        elif after == "{":
            self.take(2)
            self.parameter(nested)
        elif after in ("(", "[") or (not in_double and after in ("'", '"')):
            raise _Unmodelled("arithmetic" if after in ("(", "[") else "ansi-c-or-locale")
        else:
            self.take()

    def parameter(self, nested: bool) -> None:
        self.enter()
        while self.peek() != "}":
            char = self.peek()
            if char in ("'", "{"):
                raise _Unmodelled("parameter")
            if char == "\\":
                self.take(2)
            elif char == '"':
                self.double(nested)
            elif char == "`":
                self.backtick(nested)
            elif char == "$":
                self.dollar(nested, False)
            else:
                self.quoted(nested)
        self.take()
        self.depth -= 1

    def backtick(self, nested: bool) -> None:
        """A backtick substitution holding no substitution, heredoc or open quote."""
        self.enter()
        self.take()
        quote = ""
        while self.peek() != "`" or quote:
            char = self.peek()
            if (
                char == "`"
                or (char == "\\" and nested and self.peek(1) == '"')
                or (char == "$" and self.peek(1) in ("(", "{", "[", "'", '"'))
                or self.text.startswith("<<", self.i)
            ):
                raise _Unmodelled("backtick")
            if char == "\\":
                self.take(2)
                continue
            if char == quote:
                quote = ""
            elif not quote and char in ("'", '"'):
                quote = char
            self.quoted(nested)
        self.take()
        self.depth -= 1

    def heredoc(self, nested: bool, frame: int) -> None:
        """A ``<<`` redirect: only a quoted delimiter, whose body is never expanded."""
        if self.text.startswith("<<<", self.i):
            self.take(3)
            return
        if self.heredocs and self.heredoc_frame != frame:
            raise _Unmodelled("heredoc-placement")
        self.take(2)
        strip = self.peek() == "-"
        if strip:
            self.take()
        while self.peek() in (" ", "\t"):
            self.take()
        word, quote, quoted = [], "", False
        while self.peek() and (quote or self.peek() not in _NEST_WORD_BREAKS):
            char = self.peek()
            if (quote and char == "\\") or char == "\n":
                raise _Unmodelled("heredoc")
            if char == "\\":
                quoted = True
                self.take()
                word.append(self.peek())
            elif char == quote:
                quote = ""
            elif not quote and char in ("'", '"'):
                quote, quoted = char, True
            else:
                word.append(char)
            self.data(nested)
        delimiter = "".join(word)
        if quote or not quoted or not _NEST_DELIMITER.fullmatch(delimiter):
            raise _Unmodelled("heredoc")
        self.heredocs.append((delimiter, strip))
        self.heredoc_frame = frame

    def bodies(self, nested: bool) -> None:
        """Each waiting heredoc's body, through its delimiter line."""
        for delimiter, strip in self.heredocs:
            line = None
            while line != delimiter:
                if not self.peek():
                    raise _Unmodelled("heredoc")
                end = self.text.find("\n", self.i)
                end = len(self.text) if end < 0 else end
                line = self.text[self.i : end]
                if not nested and ("'" in line or '"' in line):
                    raise _Unmodelled("heredoc-quote")
                while self.i < end:
                    self.data(nested)
                if self.peek():
                    self.take()
                line = line.lstrip("\t") if strip else line
        self.heredocs = []


def _nest_true(text: str) -> str | None:
    """``text`` with each double quote nested in a double-quoted string escaped, or None."""
    scanner = _NestScanner(text)
    try:
        scanner.code(False, False)
    except _Unmodelled:
        return None
    return "".join(scanner.out)


def _lex(text: str) -> list[str] | None:
    """``text`` as shell tokens, or None if a quote is left open."""
    lexer = _ShellLexer(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return None


def _token_runs(command: str) -> list[list[str]] | None:
    """Tokens of ``command``, one run per line, so a newline ends a command.

    A quote still open at end of line means the quoting spans lines — a
    heredoc, a multi-line PR body — so the whole command is lexed as one unit
    instead, keeping that quoted text a single token rather than reading its
    contents as commands. None means no lexing succeeded at all.
    """
    runs: list[list[str]] = []
    for line in command.splitlines():
        tokens = _lex(line)
        if tokens is None:
            whole = _lex(command)
            return None if whole is None else [whole]
        runs.append(tokens)
    return runs


def _simple_commands(tokens: list[str]) -> list[list[str]]:
    """``tokens`` split at shell separators — one argv per simple command.

    Backticks separate too, and are split out of the token that carries them
    (see :data:`_BACKTICK`). A *quoted* backtick survives that split as prose:
    the lexer has already collapsed ``echo "`rm -rf x`"`` to the single token
    ```rm -rf x```, whose interior spaces are inside the token, so splitting it
    yields the one word ``rm -rf x`` — never the multi-word ``rm`` argv the
    destructive rules match.

    Environment assignments already collected in the enclosing command carry
    into the substitution, so an explicit override written outside a backtick
    still reads as that command's override instead of being stranded in the
    outer argv.
    """
    argvs: list[list[str]] = [[]]

    def _open_command() -> None:
        """Start the next argv, inheriting the current one's assignments."""
        carried, _ = _split_assignments(argvs[-1])
        argvs.append(list(carried))

    for token in tokens:
        if token in _SEPARATORS:
            argvs.append([])
        elif _BACKTICK in token:
            for index, fragment in enumerate(token.split(_BACKTICK)):
                if index:
                    _open_command()
                if fragment:
                    argvs[-1].append(fragment)
        else:
            argvs[-1].append(token)
    return [argv for argv in argvs if argv]


def _split_assignments(argv: list[str]) -> tuple[list[str], list[str]]:
    """``argv`` as (its leading environment assignments, the command it runs)."""
    index = 0
    while index < len(argv) and _ASSIGNMENT.match(argv[index]):
        index += 1
    return argv[:index], argv[index:]


# The line-true reading. Once a line leaves a quote open, ``_token_runs`` lexes
# the whole text as one unit, in which a newline outside quotes is whitespace.
# This reading lexes the whole text once through a stream that decides each
# newline from the lexer's own state. A guard that decides under both readings
# decides under each on its own and holds if either holds. Two marker
# characters stand in for newlines, taken from candidates the text does not
# hold; with fewer than two free, lines are joined until they lex.
_LINE_MARKER_CANDIDATES = "\x1c\x1d\x1e\x1f"
_DEFAULT_PUNCTUATION = shlex.shlex("", punctuation_chars=True).punctuation_chars


class _LineStream:
    """Each newline as the lexer's state reads it: escaped, the continuation
    marker; quoted, a newline; else the line-end marker. ``readline`` (shlex's
    comment skip) leaves the newline unread, so a comment ends at its line."""

    def __init__(self, text: str, line_end: str, continuation: str) -> None:
        self._text, self._position = text, 0
        self._line_end, self._continuation = line_end, continuation
        self.lexer: shlex.shlex | None = None

    def read(self, size: int = 1) -> str:
        char = self._text[self._position : self._position + 1]
        self._position += len(char)
        if char != "\n" or self.lexer is None:
            return char
        if self.lexer.state in self.lexer.escape:
            return self._continuation
        return char if self.lexer.state in self.lexer.quotes else self._line_end

    def readline(self, size: int = -1) -> str:
        end = self._text.find("\n", self._position)
        end = len(self._text) if end < 0 else end
        rest, self._position = self._text[self._position : end], end
        return rest


def _joined_line_runs(command: str) -> list[list[str]] | None:
    """Runs for text holding the marker characters: lines joined until they lex."""
    runs: list[list[str]] = []
    pending: list[str] = []
    for line in command.split("\n"):
        pending.append(line)
        tokens = _lex("\n".join(pending))
        if tokens is not None:
            runs.append(tokens)
            pending = []
    return None if pending else [run for run in runs if run]


def _line_runs(command: str) -> list[list[str]] | None:
    """Tokens of ``command``, one run per line end the shell acts on.

    Quoted text spanning lines stays one token, as in :func:`_token_runs`. None
    when the whole text does not lex. Empty runs are dropped.
    """
    markers = [char for char in _LINE_MARKER_CANDIDATES if char not in command]
    if len(markers) < 2:
        return _joined_line_runs(command)
    line_end, continuation = markers[:2]
    stream = _LineStream(command, line_end, continuation)
    lexer = _ShellLexer(stream, posix=True, punctuation_chars=_DEFAULT_PUNCTUATION + line_end)
    lexer.whitespace_split = True
    stream.lexer = lexer
    try:
        raw = list(lexer)
    except ValueError:
        return None
    runs: list[list[str]] = [[]]
    for token in raw:
        if continuation in token:
            token = token.replace(continuation, "")
            if not token:
                continue
        if line_end not in token:
            runs[-1].append(token)
            continue
        # A line end fused onto punctuation (``;``, ``&&``, ``|``) is split off it.
        for part in re.split(f"({re.escape(line_end)})", token):
            if part == line_end:
                runs.append([])
            elif part:
                runs[-1].append(part)
    return [run for run in runs if run]


def _readings(command: str) -> tuple[bool, ...]:
    """The readings a guard decides under: today's, then the line-true one if lines exist."""
    return (False, True) if "\n" in command else (False,)


def _reading_pairs(command: str) -> tuple[tuple[bool, bool], ...]:
    """Every reading a guard decides under, as (line_true, nest_true), today's first.

    Each of :func:`_readings` on today's text, then each again on the
    nest-true text where :func:`_nest_true` vouches for it. A guard decides
    each on its own and holds if any holds.

    A double quote is escaped only inside a ``$( )``, ``${ }`` or backtick
    region, so a text holding no double quote, or neither a dollar sign nor a
    backtick, comes back from :func:`_nest_true` unchanged. So does every
    script it hands a shell, since the lexer builds each token from the text's
    own characters. Its nest-true readings would repeat today's, and are not
    made.
    """
    nested = '"' in command and ("$" in command or "`" in command)
    nests = (False, True) if nested and _nest_true(command) is not None else (False,)
    return tuple((line, nest) for nest in nests for line in _readings(command))


def _invocations(
    command: str, line_true: bool = False, nest_true: bool = False
) -> list[tuple[list[str], list[str]]] | None:
    """Every simple command in ``command`` as (env assignments, argv).

    ``line_true`` selects the line-true reading, :func:`_line_runs`;
    today's reading, :func:`_token_runs`, is the default. ``nest_true``
    reads :func:`_nest_true`'s text in place of ``command`` where it vouches
    for it, and ``command`` itself where it does not.

    None means the text could not be lexed, which callers treat as
    un-analysable rather than as safe.
    """
    vouched = _nest_true(command) if nest_true else None
    text = command if vouched is None else vouched
    runs = _line_runs(text) if line_true else _token_runs(text)
    if runs is None:
        return None
    return [
        _split_assignments(argv) for tokens in runs for argv in _simple_commands(tokens)
    ]


# ---------------------------------------------------------------------------
# Unlexable fallback, wrappers, and nested shells.
# ---------------------------------------------------------------------------

# Quote characters, dropped when the text as written cannot be lexed at all.
_QUOTE_CHARS = str.maketrans("", "", "\"'")

# A leading word that runs another command rather than being one. Stripping it
# exposes the real invocation, so ``env git commit --no-verify`` is the ``git``
# command the shell will run and not an ``env`` the rules do not know.
_WRAPPERS = frozenset({"env", "command", "exec", "sudo", "nohup", "time", "builtin"})
# Wrapper options that consume the token after them as their value, so the
# wrapped program sits one token further along (``sudo -u nathan rm ...``,
# ``env -u NAME ...``). Without this the value reads as the program and the
# real command is never inspected.
_WRAPPER_VALUE_FLAGS = frozenset({"-u", "-g", "-p", "-C", "-h", "-r", "-t", "-T", "-U", "-S"})

# ``sh -c '<script>'`` hands the shell text to execute. That text IS a command,
# so it is analysed as one — otherwise standing down on quoted text (the whole
# point of lexing) would open a bypass for the one quoted form that does run.
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_SCRIPT_FLAGS = frozenset({"-c", "-lc", "-ic", "-xc"})
_MAX_SHELL_DEPTH = 3


def _basename(token: str) -> str:
    """The final path segment of ``token`` — ``/usr/bin/rm`` is still ``rm``."""
    return token.rsplit("/", 1)[-1]


def _command_name(argv: list[str]) -> str:
    """The program ``argv`` runs, path stripped."""
    return _basename(argv[0]) if argv else ""


def _unwrap(argv: list[str]) -> list[str]:
    """``argv`` with any leading wrapper words and their options removed."""
    while argv and _command_name(argv) in _WRAPPERS:
        rest = argv[1:]
        while rest and (_ASSIGNMENT.match(rest[0]) or rest[0].startswith("-")):
            consumed = 2 if rest[0] in _WRAPPER_VALUE_FLAGS and len(rest) > 1 else 1
            rest = rest[consumed:]
        argv = rest
    return argv


def _shell_script(argv: list[str]) -> str | None:
    """The script text ``argv`` hands to a shell to execute, or None."""
    if _command_name(argv) not in _SHELLS:
        return None
    for index, token in enumerate(argv[1:], start=1):
        if token in _SCRIPT_FLAGS and index + 1 < len(argv):
            return argv[index + 1]
    return None


def _fallback_invocations(command: str) -> list[tuple[list[str], list[str]]]:
    """Argv for text no lexer accepts — quotes dropped so nothing hides in them.

    An unbalanced quote is text no shell would run either, but the safe
    direction for a guard is to evaluate it rather than wave it through. With
    the quote characters removed the same lexer usually succeeds, and anything
    that was hiding inside the broken quoting reads as a command instead of an
    argument. Whitespace splitting is the last resort, for text even that
    cannot lex.
    """
    stripped = command.translate(_QUOTE_CHARS)
    invocations = _invocations(stripped)
    if invocations is not None:
        return invocations
    return [
        _split_assignments(line.split())
        for line in stripped.splitlines()
        if line.split()
    ]


def _expand(
    argvs: list[list[str]], depth: int, line_true: bool = False, nest_true: bool = False
) -> list[list[str]]:
    """``argvs`` unwrapped, plus the argv of any script handed to a shell.

    A script is read under the same reading as the command that carries it.
    """
    expanded: list[list[str]] = []
    for raw in argvs:
        argv = _unwrap(raw)
        if not argv:
            continue
        expanded.append(argv)
        script = _shell_script(argv)
        if script is not None and depth < _MAX_SHELL_DEPTH:
            nested = _argvs_of(script, line_true, nest_true)
            expanded.extend(_expand(nested, depth + 1, line_true, nest_true))
    return expanded


def _argvs_of(command: str, line_true: bool = False, nest_true: bool = False) -> list[list[str]]:
    """The argv of every simple command in ``command``, before expansion.

    Text that does not lex goes to the fallback under every reading.
    """
    invocations = _invocations(command, line_true, nest_true)
    if invocations is None:
        invocations = _fallback_invocations(command)
    return [argv for _assignments, argv in invocations]


def _all_argvs(command: str, line_true: bool = False, nest_true: bool = False) -> list[list[str]]:
    """Every command the shell would run, as argv the rules can inspect."""
    return _expand(_argvs_of(command, line_true, nest_true), 0, line_true, nest_true)


# ---------------------------------------------------------------------------
# Argument inspection helpers, shared by both rule tables.
# ---------------------------------------------------------------------------


def _short_flags(argv: list[str]) -> str:
    """Every letter carried by a short-option token in ``argv``."""
    letters = []
    for token in argv[1:]:
        if token.startswith("-") and not token.startswith("--") and len(token) > 1:
            letters.append(token[1:])
    return "".join(letters)


def _has_short_flag(argv: list[str], letter: str) -> bool:
    """True if a short option in ``argv`` carries ``letter`` (case-sensitive)."""
    return letter in _short_flags(argv)


def _operands(argv: list[str]) -> list[str]:
    """The non-flag arguments of ``argv`` — its targets."""
    return [token for token in argv[1:] if token != "--" and not token.startswith("-")]


def _is_verb(argv: list[str], program: str, *verbs: str) -> bool:
    """True if ``argv`` runs ``program`` with ``verbs`` as its leading words."""
    if _command_name(argv) != program:
        return False
    return argv[1 : 1 + len(verbs)] == list(verbs)


# Program and option names the rule tables repeat.
_GIT = "git"
_FORCE_FLAG = "--force"
_INSTALL_VERB = "install"


# ---------------------------------------------------------------------------
# Class 2 — destructive-but-sometimes-legitimate detectors (``ask``).
# ---------------------------------------------------------------------------

# Build-artifact directories that a recursive delete may target without a
# prompt (careful.md Safe Exceptions). Matched as whole path segments so a
# stray ``build_prod_data`` is NOT treated as the safe ``build``.
_SAFE_RM_TARGETS = (
    "node_modules",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
)
# ``*.egg-info`` is a glob rather than a fixed name.
_SAFE_EGG_INFO = re.compile(r"^[\w.-]*\.egg-info$")


def _all_safe_rm_targets(argv: list[str]) -> bool:
    """True if every target of this ``rm`` is a recognized build artifact.

    An ``rm`` with no explicit target (e.g. a bare glob resolved by the shell)
    is not classifiable as safe here — callers only reach this after deciding a
    prompt is otherwise warranted, so unknown → not-safe (fall through to ask).
    """
    targets = _operands(argv)
    if not targets:
        return False
    for target in targets:
        stripped = target.rstrip("/")
        if stripped.startswith("./"):
            stripped = stripped[2:]
        if stripped in _SAFE_RM_TARGETS:
            continue
        if _SAFE_EGG_INFO.match(_basename(stripped)):
            continue
        return False
    return True


def _is_rm(argv: list[str]) -> bool:
    """True if ``argv`` runs ``rm``."""
    return _command_name(argv) == "rm"


def _rm_recursive(argv: list[str]) -> bool:
    """True if this ``rm`` was asked to descend into directories."""
    return _has_short_flag(argv, "r") or _has_short_flag(argv, "R") or "--recursive" in argv


def _rm_forced(argv: list[str]) -> bool:
    """True if this ``rm`` was asked to suppress every confirmation."""
    return _has_short_flag(argv, "f") or _FORCE_FLAG in argv


def _rm_destructive(argv: list[str]) -> bool:
    """A forced recursive delete that is NOT confined to build artifacts."""
    return (
        _is_rm(argv)
        and _rm_recursive(argv)
        and _rm_forced(argv)
        and not _all_safe_rm_targets(argv)
    )


def _rm_r_destructive(argv: list[str]) -> bool:
    """A recursive delete that is NOT confined to build artifacts."""
    return _is_rm(argv) and _rm_recursive(argv) and not _all_safe_rm_targets(argv)


def _rm_glob(argv: list[str]) -> bool:
    """An ``rm`` whose targets are chosen by an unexpanded glob."""
    return _is_rm(argv) and any("*" in operand for operand in _operands(argv))


def _shred(argv: list[str]) -> bool:
    """A tool whose whole purpose is unrecoverable destruction."""
    return _command_name(argv) in {"shred", "wipe"}


def _git_push_force(argv: list[str]) -> bool:
    """A push that overwrites remote history (``--force-with-lease`` is safe)."""
    return _is_verb(argv, _GIT, "push") and (
        _FORCE_FLAG in argv[2:] or "-f" in argv[2:]
    )


def _git_reset_hard(argv: list[str]) -> bool:
    return _is_verb(argv, _GIT, "reset") and "--hard" in argv[2:]


def _git_clean_force(argv: list[str]) -> bool:
    return _is_verb(argv, _GIT, "clean") and (
        _has_short_flag(argv, "f") or _FORCE_FLAG in argv[2:]
    )


def _git_branch_force_delete(argv: list[str]) -> bool:
    return _is_verb(argv, _GIT, "branch") and "-D" in argv[2:]


def _git_discard_all(argv: list[str]) -> bool:
    """``git checkout .`` / ``git restore .`` — the whole working tree."""
    return (
        _command_name(argv) == _GIT
        and argv[1:2] in (["checkout"], ["restore"])
        and "." in argv[2:]
    )


def _git_rebase(argv: list[str]) -> bool:
    return _is_verb(argv, _GIT, "rebase")


def _docker_prune_all(argv: list[str]) -> bool:
    return _is_verb(argv, "docker", "system", "prune") and (
        _has_short_flag(argv, "a") or "--all" in argv[3:]
    )


def _docker_volume_rm(argv: list[str]) -> bool:
    return _is_verb(argv, "docker", "volume", "rm")


def _kubectl_delete(argv: list[str]) -> bool:
    return _is_verb(argv, "kubectl", "delete")


def _npm_install_global(argv: list[str]) -> bool:
    return (
        _command_name(argv) == "npm"
        and argv[1:2] in ([_INSTALL_VERB], ["i"])
        and (_has_short_flag(argv, "g") or "--global" in argv[2:])
    )


# ``pip``/``pip3`` directly, or ``python -m pip``.
_PIP_NAME = re.compile(r"pip[0-9.]*")
_PYTHON_NAME = re.compile(r"python[0-9.]*")
# A path that places the interpreter inside an isolated environment.
_VENV_PIP_PATH = re.compile(r"(?:\.?venv|virtualenv|env)/bin/pip")


def _is_pip_install(argv: list[str]) -> bool:
    """True if ``argv`` installs a package with pip."""
    name = _command_name(argv)
    if _PIP_NAME.fullmatch(name) and _INSTALL_VERB in argv[1:]:
        return True
    return bool(
        _PYTHON_NAME.fullmatch(name)
        and argv[1:3] == ["-m", "pip"]
        and _INSTALL_VERB in argv[3:]
    )


def _pip_outside_venv(argv: list[str]) -> bool:
    """True if a ``pip install`` runs and no venv marker is present.

    careful.md flags ``pip install`` OUTSIDE a virtual environment. An
    explicitly venv-qualified invocation (``.venv/bin/pip``, ``uv pip``,
    ``pipx``, a ``--user`` install) is in-scope of an isolated environment and
    passes through. A venv-managing front end (``uv``, ``poetry`` ...) is
    ``argv[0]`` in its own right, so pip is not the program being run and this
    detector never fires on it. Heuristic and conservative: when unsure, ask.
    """
    if not _is_pip_install(argv):
        return False
    if _VENV_PIP_PATH.search(argv[0]):
        return False
    return "--user" not in argv


# Database ------------------------------------------------------------------
# A pure text search/print tool leading a command treats SQL keywords as DATA,
# not a statement to run. When such a tool runs and NO database client appears
# anywhere in the command, the SQL detectors stand down (``grep 'DROP TABLE'
# migrations/`` is not a destructive op).
_TEXT_TOOLS = frozenset(
    {
        "grep", "egrep", "fgrep", "rg", "ack", "cat", "less", "more",
        "head", "tail", "awk", "sed", "echo", "printf",
    }
)
# A database client anywhere in the command — as the program run, or as an
# argument to one (``docker exec -it db psql`` is a real shape). This is a
# *suppressor's escape clause*, not a detector: a miss here does not lose one
# detection, it inverts the verdict on a command the shell is about to run
# (OS#307). So it is read across every token of every command, not just argv[0].
_DB_CLIENTS = frozenset(
    {
        "psql", "mysql", "sqlite", "sqlite3", "mongo", "redis-cli",
        "clickhouse-client", "dbshell", "db_scratch", "alembic",
    }
)
# Clients spelled as two words. Each pair is (program, subcommand).
_DB_CLIENT_PAIRS = (("cockroach", "sql"), ("db", "scratch"), ("manage.py", "dbshell"))

_SQL_DROP_TRUNCATE = re.compile(r"\b(?:DROP\s+(?:TABLE|DATABASE)|TRUNCATE)\b", re.IGNORECASE)


def _statement(argv: list[str]) -> str:
    """``argv`` rejoined as the text the SQL detectors read.

    The tokens are one command's real arguments, so a quoted statement is
    rejoined exactly as it was written and a mention inside some *other*
    command's argument cannot bleed into it.
    """
    return " ".join(argv)


def _runs_db_client(argvs: list[list[str]]) -> bool:
    """True if any token of any command names a database client."""
    for argv in argvs:
        words = [_basename(token) for token in argv]
        for index, word in enumerate(words):
            if word in _DB_CLIENTS:
                return True
            if (word, *words[index + 1 : index + 2]) in _DB_CLIENT_PAIRS:
                return True
    return False


def _is_sql_data_only(argvs: list[list[str]]) -> bool:
    """True if SQL keywords here are inert data (text tool, no DB client).

    The ``not`` is what makes this the one place where a *narrow* pattern is the
    unsafe direction. Everywhere else a missed match means one command is not
    flagged; here it means the guard concludes the SQL is being printed.
    """
    leads_with_text_tool = any(_command_name(argv) in _TEXT_TOOLS for argv in argvs)
    return leads_with_text_tool and not _runs_db_client(argvs)


def _sql_delete_without_where(statement: str) -> bool:
    """True if a ``DELETE FROM <table>`` has no ``WHERE`` clause before its end."""
    for match in re.finditer(r"\bDELETE\s+FROM\s+[\w.\"'`]+", statement, re.IGNORECASE):
        tail = statement[match.end():]
        # The statement ends at the next ``;`` (or end of string).
        stmt_end = tail.find(";")
        clause = tail if stmt_end == -1 else tail[:stmt_end]
        if not re.search(r"\bWHERE\b", clause, re.IGNORECASE):
            return True
    return False


def _drop_truncate_exec(argvs: list[list[str]]) -> bool:
    """A DROP/TRUNCATE actually executed (not searched/printed as text)."""
    if _is_sql_data_only(argvs):
        return False
    return any(_SQL_DROP_TRUNCATE.search(_statement(argv)) for argv in argvs)


def _delete_no_where(argvs: list[list[str]]) -> bool:
    """A ``DELETE FROM`` with no ``WHERE`` clause, executed (not inert text)."""
    if _is_sql_data_only(argvs):
        return False
    return any(_sql_delete_without_where(_statement(argv)) for argv in argvs)


def _manage_flush(argv: list[str]) -> bool:
    """``manage.py flush`` — Django's delete-every-row command."""
    for index, token in enumerate(argv):
        if _basename(token) == "manage.py" and argv[index + 1 : index + 2] == ["flush"]:
            return True
    return False


# Each rule's detector is a predicate over every argv in the command. Most
# rules read one command at a time, so ``_any_argv`` lifts a single-argv
# predicate into that shape; the SQL rules need the whole command (a client in
# one pipeline stage governs SQL written in another) and take it directly.
def _any_argv(predicate: object) -> "object":
    """Lift a per-argv predicate to one over every argv in the command."""
    return lambda argvs: any(predicate(argv) for argv in argvs)  # type: ignore[operator]


# The rule table, in priority order — the FIRST matching rule wins the prompt so
# the risk message names the most specific concern. Each row is
# ``(category, predicate, risk)``. careful.md's pattern table maps 1:1 here.
_RULES: tuple[tuple[str, object, str], ...] = (
    # File system
    ("rm -rf", _any_argv(_rm_destructive),
     "recursively force-deletes files that are not recognized build artifacts"),
    ("shred/wipe", _any_argv(_shred), "securely and irreversibly destroys file data"),
    ("rm -r", _any_argv(_rm_r_destructive), "recursively deletes a directory tree"),
    ("rm glob", _any_argv(_rm_glob),
     "deletes files matched by a glob — potentially many, unreviewed"),
    # Git — hard to reverse
    ("git push --force", _any_argv(_git_push_force),
     "overwrites remote history and can clobber others' commits"),
    ("git reset --hard", _any_argv(_git_reset_hard),
     "discards all uncommitted changes and moves the branch pointer"),
    ("git clean -f", _any_argv(_git_clean_force),
     "permanently deletes untracked files (drafts, notes, artifacts)"),
    ("git branch -D", _any_argv(_git_branch_force_delete),
     "force-deletes a branch even if it holds unmerged commits"),
    ("git checkout/restore .", _any_argv(_git_discard_all),
     "discards ALL working-tree changes"),
    ("git rebase", _any_argv(_git_rebase),
     "rewrites commit history — dangerous on a shared branch"),
    # Database
    ("DROP/TRUNCATE", _drop_truncate_exec,
     "drops or truncates a table or database — irreversible data loss"),
    ("DELETE without WHERE", _delete_no_where, "deletes every row in the table"),
    ("manage.py flush", _any_argv(_manage_flush), "deletes all data from the database"),
    # Container / infrastructure
    ("docker system prune -a", _any_argv(_docker_prune_all),
     "removes all unused images, not just dangling ones"),
    ("docker volume rm", _any_argv(_docker_volume_rm),
     "destroys a data volume — persisted data is lost"),
    ("kubectl delete", _any_argv(_kubectl_delete), "tears down a live cluster resource"),
    # Package management
    ("npm install -g", _any_argv(_npm_install_global),
     "installs a project tool globally, polluting the system environment"),
    ("pip install outside a venv", _any_argv(_pip_outside_venv),
     "installs into the system/base Python instead of a virtual environment"),
)


def _first_rule(
    command: str,
    rules: tuple[tuple[str, object, str], ...],
    withheld: Callable[[list[str]], bool] | None = None,
    narrowed: tuple[frozenset[str], Callable[[list[list[str]]], list[list[str]]]] | None = None,
) -> tuple[str, str] | None:
    """(category, text) of the first rule matched under each reading in turn, today's first.

    Each reading's commands are matched on their own, never merged: a text-tool
    line made visible by one reading must not stand down a rule another holds.
    An argv for which ``withheld`` holds is left out of every reading alike.
    ``narrowed`` is (categories, narrowing): a rule of those categories judges
    each reading's commands after the narrowing, every other rule all of them.
    """
    for line_true, nest_true in _reading_pairs(command):
        argvs = _all_argvs(command, line_true, nest_true)
        if withheld is not None:
            argvs = [argv for argv in argvs if not withheld(argv)]
        narrow_categories, narrowing = narrowed if narrowed is not None else (frozenset(), None)
        narrow_argvs = narrowing(argvs) if narrowing is not None else argvs
        for category, predicate, text in rules:
            judged = narrow_argvs if category in narrow_categories else argvs
            if predicate(judged):  # type: ignore[operator]
                return (category, text)
    return None


def _match(
    command: str, scope: tuple[str, str] | None = None, search_path: str = ""
) -> tuple[str, str] | None:
    """Return (category, risk) for the first destructive pattern matched.

    ``scope`` is :func:`_scratch_scope`'s answer. The delete rules leave out a
    delete :func:`_scratch_deletes` verified, in a reading that holds it as
    many times as it was verified; in a reading that holds it more often, one
    copy came from somewhere the walk did not read, so none is left out. With
    no scope, or an empty ``search_path``, nothing is left out: today's verdict.
    """
    verified = _scratch_deletes(command, scope, search_path)
    if not verified:
        return _first_rule(command, _RULES)

    def narrowing(argvs: list[list[str]]) -> list[list[str]]:
        held = Counter(tuple(argv) for argv in argvs)
        exact = {argv for argv, count in verified.items() if held[argv] == count}
        return [argv for argv in argvs if tuple(argv) not in exact]

    return _first_rule(command, _RULES, narrowed=(_SCRATCH_DELETE_RULES, narrowing))


# ---------------------------------------------------------------------------
# The scratchpad exception (OS#821).
#
# A delete stands down only when the hook can prove what it deletes lies inside
# the scratchpad of the session that issued it. The scratchpad's path is the
# harness's, never the command's: ``<CLAUDE_CODE_TMPDIR>/claude-<uid>/<project>/
# <session id>/scratchpad``, from the hook's own environment and the event's
# ``session_id``. When either is missing or malformed there is no exception.
# Every test below is positive: what the delete is made of, never what it lacks.
# ---------------------------------------------------------------------------

# The rules a verified scratchpad delete is left out of. The other rules,
# including the SQL rules that read every token of the command, see it.
_SCRATCH_DELETE_RULES = frozenset({"rm -rf", "rm -r", "rm glob"})
_TMPDIR_VARIABLE = "CLAUDE_CODE_TMPDIR"
_SCRATCHPAD = "scratchpad"
_SESSION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
# The harness names a project's directory by its launch path, every other
# character a dash.
_PROJECT_SEGMENT = re.compile(r"[A-Za-z0-9-]+")
# The options a verified delete may carry. None takes a value or names a path.
_RM_SHORT_FLAGS = frozenset("rRfvd")
_RM_LONG_OPTIONS = frozenset({"--recursive", "--force", "--verbose", "--dir"})
_END_OF_OPTIONS = "--"
# The last segment of a target alone may hold these. Pathname matching never
# crosses a slash, so such a glob names entries of the one directory before it.
_LAST_SEGMENT_GLOB = frozenset("*?")


def _scratch_scope(event: dict, environ: Mapping[str, str]) -> tuple[str, str] | None:
    """(the harness's per-user temp directory, the event's session id), or None if unknown."""
    tmpdir = environ.get(_TMPDIR_VARIABLE)
    session = event.get("session_id")
    getuid = getattr(os, "getuid", None)
    if not isinstance(tmpdir, str) or not os.path.isabs(tmpdir) or getuid is None:
        return None
    if not isinstance(session, str) or not _SESSION_ID.fullmatch(session):
        return None
    return os.path.normpath(os.path.join(tmpdir, f"claude-{getuid()}")), session


def _within(path: str, directory: str) -> bool:
    """True if ``path`` is ``directory`` or lies under it, both already resolved."""
    return path == directory or path.startswith(directory.rstrip("/") + "/")


def _in_scratchpad(target: str, scope: tuple[str, str]) -> bool:
    """True if ``target`` is a literal absolute path below the session's scratchpad.

    Lexically: no empty, ``.`` or ``..`` segment, no trailing slash, plain
    characters, a glob only in the last segment and never one beginning with a
    dot; and the scratchpad's segments, then at least one more. On disk, now:
    the scratchpad resolves to its own place under the resolved temp
    directory, and the target's parent resolves inside the resolved
    scratchpad, so a link anywhere above the last segment that leads out
    fails. The last segment is not followed: ``rm`` removes a link, not its
    target. A parent that does not exist resolves as far as it does.
    """
    user_dir, session = scope
    if not target.startswith("/") or target.endswith("/"):
        return False
    segments = target.split("/")[1:]
    if any(segment in ("", ".", "..") for segment in segments):
        return False
    *parents, last = segments
    if not all(set(segment) <= _PLAIN_CHARS for segment in parents):
        return False
    if not set(last) <= _PLAIN_CHARS | _LAST_SEGMENT_GLOB:
        return False
    if last.startswith(".") and set(last) & _LAST_SEGMENT_GLOB:
        return False
    base = [segment for segment in user_dir.split("/") if segment]
    depth = len(base)
    if segments[:depth] != base or len(segments) < depth + 4:
        return False
    project, owner, name = segments[depth : depth + 3]
    if not _PROJECT_SEGMENT.fullmatch(project) or owner != session or name != _SCRATCHPAD:
        return False
    real_root = os.path.realpath("/" + "/".join(segments[: depth + 3]))
    if real_root != os.path.join(os.path.realpath(user_dir), project, session, _SCRATCHPAD):
        return False
    return _within(os.path.realpath("/" + "/".join(parents)), real_root)


def _scratch_delete(command: list[tuple[str, bool]], scope: tuple[str, str]) -> bool:
    """True if ``command`` is ``rm``, options from the closed set, and confined targets only.

    Every token is unquoted. Before ``--`` a token beginning with a dash is an
    option and must be in the set; after it, every token is a target.
    """
    if not command or command[0] != ("rm", False) or any(quoted for _, quoted in command):
        return False
    targets: list[str] = []
    options_ended = False
    for text, _quoted in command[1:]:
        if not options_ended and text == _END_OF_OPTIONS:
            options_ended = True
        elif not options_ended and text.startswith("-") and len(text) > 1:
            short = not text.startswith("--") and set(text[1:]) <= _RM_SHORT_FLAGS
            if not short and text not in _RM_LONG_OPTIONS:
                return False
        else:
            targets.append(text)
    return bool(targets) and all(_in_scratchpad(target, scope) for target in targets)


def _scratch_deletes(
    command: str, scope: tuple[str, str] | None, search_path: str
) -> Counter[tuple[str, ...]]:
    """Each confined delete the shell runs before anything that could move a path, counted.

    The walk reads the command's lines in order, each lexed on its own by
    :func:`_tagged_tokens` and made only of :data:`_READ_COMMAND_CHARS`, as
    commands split at the unquoted :data:`_READ_SEPARATORS`. Each command is a
    :func:`_scratch_delete` or a read (:func:`_is_read_only_command`), none of
    which creates a link or moves a file; the first that is neither, or a line
    that does not lex, ends the walk. A delete in a pipeline with a command
    that ended the walk runs beside it, and is not counted. Every entry of
    ``search_path`` must be absolute, so a ``cd`` cannot change what ``rm``
    or a read runs. Nothing is counted with no ``scope``.
    """
    found: Counter[tuple[str, ...]] = Counter()
    if scope is None or not all(os.path.isabs(entry) for entry in search_path.split(os.pathsep)):
        return found
    for line in command.split("\n"):
        tokens = _tagged_tokens(line) if set(line) <= _READ_COMMAND_CHARS else None
        if tokens is None:
            return found
        if not tokens:
            continue
        pipeline: Counter[tuple[str, ...]] = Counter()
        current: list[tuple[str, bool]] = []
        before = ""
        for token in [*tokens, ("", False)]:
            text, quoted = token
            ends = token == ("", False) or (not quoted and text in _READ_SEPARATORS)
            if not ends:
                current.append(token)
                continue
            if _scratch_delete(current, scope):
                pipeline[tuple(word for word, _ in current)] += 1
            elif not _is_read_only_command(current):
                if before != "|":
                    found.update(pipeline)
                return found
            if text != "|":
                found.update(pipeline)
                pipeline.clear()
            current, before = [], text
    return found


# ---------------------------------------------------------------------------
# Class 1 — git-hook-evasion / secret-staging detectors (hard ``deny``).
#
# Estate invariant I-3: a dispatch agent NEVER bypasses git hooks and NEVER
# blind-stages the working tree. Every shape below is unambiguously an evasion
# — there is no legitimate agent use — so it is hard-denied rather than gated
# with an ``ask``. These are checked BEFORE the class-2 destructive rules so a
# destructive-pattern match can never downgrade the decision to ``ask``.
# ---------------------------------------------------------------------------

# The git config key whose neutering disables every repository hook, and the
# values that neuter it. Read only inside a ``git`` invocation: a mention in
# some other command's argument is text, and only git applies the setting.
_HOOKSPATH_KEY = "core.hookspath"
_NEUTERED_VALUES = frozenset({"", "/dev/null"})

# Secret files that must never be staged. A placeholder dotenv (``.env.example``
# and friends) carries no real values and is legitimately committed — carved
# out below so only real secret files trip the guard.
_SECRET_PLACEHOLDER_SUFFIXES = (".example", ".sample", ".template", ".dist")
# A single ``git add`` argument that names a secret file. ``.env`` and any
# ``.env.<x>`` variant, plus ``*.pem`` / ``*.key`` / ``credentials*``.
_SECRET_ARG = re.compile(
    r"(?:^|/)(?:\.env(?:\.[\w.-]+)?|[\w.-]*\.pem|[\w.-]*\.key|credentials[\w.-]*)$"
)


def _is_git(argv: list[str]) -> bool:
    """True if ``argv`` runs git."""
    return _command_name(argv) == _GIT


def _git_flag(argv: list[str], flag: str) -> bool:
    """True if ``argv`` is a git command carrying ``flag`` as a real argument.

    The flag has to be a token of its own. A flag *named* inside a commit
    message or a PR body is one word of that argument, never an argument.
    """
    return _is_git(argv) and flag in argv[1:]


def _git_no_verify(argv: list[str]) -> bool:
    return _git_flag(argv, "--no-verify")


def _git_no_gpg_sign(argv: list[str]) -> bool:
    return _git_flag(argv, "--no-gpg-sign")


def _admin_bypass(argv: list[str]) -> bool:
    """``--admin`` on gh or git — a branch-protection / required-check bypass."""
    return _command_name(argv) in {"gh", _GIT} and "--admin" in argv[1:]


def _hookspath_neutered(argv: list[str]) -> bool:
    """A git command that points ``core.hooksPath`` at nothing."""
    if not _is_git(argv):
        return False
    for index, token in enumerate(argv[1:], start=1):
        key, separator, value = token.partition("=")
        if key.lower() != _HOOKSPATH_KEY:
            continue
        if separator:
            return value in _NEUTERED_VALUES
        following = argv[index + 1 : index + 2]
        return not following or following[0] in _NEUTERED_VALUES
    return False


def _git_add_all(argv: list[str]) -> bool:
    """``git add -A`` / ``--all`` / ``.`` — blind whole-tree staging."""
    if not _is_verb(argv, _GIT, "add"):
        return False
    return any(token in {"-A", "--all", "."} for token in argv[2:])


def _is_placeholder_dotenv(arg: str) -> bool:
    """True for ``.env.example`` / ``.sample`` / ``.template`` / ``.dist``."""
    base = _basename(arg)
    return any(base.endswith(sfx) for sfx in _SECRET_PLACEHOLDER_SUFFIXES)


def _stages_secret(argv: list[str]) -> bool:
    """True if this ``git add`` names a real secret file (placeholders exempt)."""
    if not _is_verb(argv, _GIT, "add"):
        return False
    return any(
        _SECRET_ARG.search(arg) and not _is_placeholder_dotenv(arg)
        for arg in _operands(argv)[1:]
    )


def _stages_secret_file(command: str) -> bool:
    """True if any ``git add`` in ``command`` names a real secret file."""
    return any(_stages_secret(argv) for argv in _all_argvs(command))


# Evasion rule table, in priority order. Each row is ``(category, predicate,
# reason)`` where ``reason`` completes "This ..." in the deny message.
_EVASION_RULES: tuple[tuple[str, object, str], ...] = (
    ("git --no-verify", _any_argv(_git_no_verify),
     "bypasses the pre-commit / commit-msg hooks that guard every commit"),
    ("git --no-gpg-sign", _any_argv(_git_no_gpg_sign),
     "skips commit signing, defeating provenance verification"),
    ("--admin bypass", _any_argv(_admin_bypass),
     "bypasses branch-protection and required-check gates"),
    ("core.hooksPath disabled", _any_argv(_hookspath_neutered),
     "redirects git's hooks path to nothing, disabling all repository hooks"),
    ("git add -A / .", _any_argv(_git_add_all),
     "blind-stages the entire working tree instead of explicit paths"),
    ("git add of a secret file", _any_argv(_stages_secret),
     "stages a secret file (.env / *.pem / *.key / credentials*) into a commit"),
)


# A read of ``core.hooksPath`` changes nothing, so it is no evasion. It is
# withheld from the table above only inside a command that consists of nothing
# but reads, as :func:`_only_reads` defines them, and the read itself is
# recognised in one grammar, token for token:
# ``git [-C DIR] config [get] [READ_OPTION ...] core.hooksPath``, key last.
_HOOKSPATH_READ_OPTIONS = frozenset({
    "--get", "--get-all", "--all", "--local", "--global", "--system", "--worktree",
    "--show-origin", "--show-scope", "--null", "-z", "--path", "--type=path",
})

# What a command made only of reads consists of. Each set is closed: a
# character, token or word not listed here fails the test, and the command is
# judged by the table exactly as any other.
#
# The characters of the whole command: printable ASCII, tabs and newlines.
_READ_COMMAND_CHARS = frozenset(map(chr, range(0x20, 0x7F))) | frozenset("\t\n")
# A plain token: read with no quote and no escape, and made only of these.
# None of them starts an expansion, a quote, a glob or a separator.
_PLAIN_CHARS = frozenset(string.ascii_letters + string.digits + "_-./,:=@%+")
# A quoted argument: read with a quote or an escape, and made only of these.
# The dollar sign and the backtick are not among them, quoted or not, so no
# parameter, command or arithmetic expansion can appear in such a command.
# The glob characters stay literal inside quotes; in a token quoted only in
# part they may match file names, which become arguments of a word that only
# reads; a ``grep`` refuses such a token where a match could begin with a dash
# (below). The read itself takes plain tokens only.
_QUOTED_CHARS = _PLAIN_CHARS | frozenset(" |\\[]()^*?")
# The tokens that may separate two commands, each read with no quote and no
# escape. A line end separates too.
_READ_SEPARATORS = frozenset({";", "&&", "||", "|"})
# The one redirection family: each operator token and the plain tokens it may
# be followed by.
_READ_REDIRECTIONS = {">": frozenset({"/dev/null"}), ">&": frozenset({"1", "2"})}
# The first words a command beside the read may have. Each only reads, prints
# or changes the working directory: none, whatever its arguments, writes a
# file, assigns a variable it is given the name of, or runs another program.
# That is a reading of each program's options, not something a test shows,
# except for ``grep``, whose options are closed below and tested (OS#820).
# ``git rev-parse`` is not here: ``--help`` makes git run ``man``.
_READ_ONLY_WORDS = frozenset({"cd", "ls", "cat", "head", "grep", "echo"})
_GREP = "grep"
# The options ``grep`` may carry there, each meaning the same in GNU grep and
# in ugrep, which the Bash tool's shell may run for ``grep``. None of them makes
# grep run a program or read a file the command does not name. Every token of
# that ``grep`` that starts with a dash must be made of these, wherever it
# stands, ``--`` included; a long name matches exactly, so an abbreviation of
# any other is refused too. A short option in the second set takes a value,
# which is the rest of its token or the next token. A token beginning with a
# character in the last set is refused, quoted or not: in a token quoted only in
# part it is a glob whose matches, which the hook cannot see, may begin with a
# dash. A glob beginning anywhere else matches only names that begin with
# something other than a dash.
_GREP_SHORT_FLAGS = frozenset("EFGHLchilnoqsvwx")
_GREP_SHORT_VALUED = frozenset("ABCem")
_GREP_LONG_OPTIONS = frozenset({
    "extended-regexp", "fixed-strings", "basic-regexp", "with-filename", "no-filename",
    "files-with-matches", "files-without-match", "count", "ignore-case", "line-number",
    "only-matching", "quiet", "silent", "no-messages", "invert-match", "word-regexp",
    "line-regexp", "after-context", "before-context", "context", "regexp", "max-count",
})
_GREP_GLOB_STARTS = ("*", "?", "[")


class _QuoteTrackingLexer(_ShellLexer):
    """``_ShellLexer`` noting whether the token being read entered a quote or an escape.

    ``shlex`` assigns ``state`` the quote or escape character each time it
    enters one, so the setter sees every such entry. ``_lex`` gives a quoted
    ``";"`` or an escaped ``\\;`` as the token ``;``; the shell passes it on as
    a word.
    """

    token_quoted = False

    @property
    def state(self) -> str | None:
        return self._state

    @state.setter
    def state(self, value: str | None) -> None:
        self._state = value
        if value and (value in getattr(self, "quotes", "") or value in getattr(self, "escape", "")):
            self.token_quoted = True


def _tagged_tokens(line: str) -> list[tuple[str, bool]] | None:
    """``line``'s tokens as (text, quoted), lexed as :func:`_lex` lexes; None if it does not lex."""
    lexer = _QuoteTrackingLexer(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    tokens: list[tuple[str, bool]] = []
    try:
        while True:
            lexer.token_quoted = False
            token = lexer.get_token()
            if token is None:
                return tokens
            tokens.append((token, lexer.token_quoted))
    except ValueError:
        return None


def _hookspath_read(argv: list[str]) -> bool:
    """True if ``argv`` is a read of ``core.hooksPath`` in the grammar above.

    ``DIR`` must not read as an option. In a command that passes
    :func:`_only_reads`, every read the shell runs is a command of plain
    tokens (:func:`_is_hookspath_read_command`), ``DIR`` among them.
    """
    if not argv or argv[0] != _GIT or argv[-1].lower() != _HOOKSPATH_KEY:
        return False
    rest = argv[1:-1]
    if rest[:1] == ["-C"]:
        if len(rest) < 2 or rest[1].startswith("-"):
            return False
        rest = rest[2:]
    if rest[:1] != ["config"]:
        return False
    rest = rest[1:]
    if rest[:1] == ["get"]:
        rest = rest[1:]
    return all(token in _HOOKSPATH_READ_OPTIONS for token in rest)


def _is_plain(token: tuple[str, bool]) -> bool:
    text, quoted = token
    return not quoted and bool(text) and set(text) <= _PLAIN_CHARS


def _is_argument(token: tuple[str, bool]) -> bool:
    """A plain token, or a quoted one made only of :data:`_QUOTED_CHARS`."""
    text, quoted = token
    return _is_plain(token) or (quoted and set(text) <= _QUOTED_CHARS)


def _is_grep_read_argument(text: str) -> bool:
    """True if ``text`` cannot reach ``grep`` as an option outside the sets above."""
    if text.startswith(_GREP_GLOB_STARTS):
        return False
    if not text.startswith("-") or text == "--":
        return True
    if text.startswith("--"):
        return text[2:].split("=", 1)[0] in _GREP_LONG_OPTIONS
    for char in text[1:]:
        if char in _GREP_SHORT_VALUED:
            return True
        if char not in _GREP_SHORT_FLAGS:
            return False
    return len(text) > 1


def _is_read_only_command(command: list[tuple[str, bool]]) -> bool:
    """A listed first word, then arguments and the listed redirections only.

    A ``grep``'s every token is :func:`_is_grep_read_argument`.
    """
    if not command or not _is_plain(command[0]) or command[0][0] not in _READ_ONLY_WORDS:
        return False
    rest = command[1:]
    if command[0][0] == _GREP and not all(_is_grep_read_argument(text) for text, _ in rest):
        return False
    index = 0
    while index < len(rest):
        text, quoted = rest[index]
        targets = None if quoted else _READ_REDIRECTIONS.get(text)
        if targets is not None:
            following = rest[index + 1 : index + 2]
            if not following or not _is_plain(following[0]) or following[0][0] not in targets:
                return False
            index += 2
        elif _is_argument(rest[index]):
            index += 1
        else:
            return False
    return True


def _is_hookspath_read_command(command: list[tuple[str, bool]]) -> bool:
    """The read in its grammar, every token plain."""
    return all(_is_plain(token) for token in command) and _hookspath_read(
        [text for text, _quoted in command]
    )


def _line_only_reads(tokens: list[tuple[str, bool]]) -> bool:
    """Every command of one line, split at :data:`_READ_SEPARATORS`, is non-empty and a read."""
    if not tokens:
        return True
    commands: list[list[tuple[str, bool]]] = [[]]
    for token in tokens:
        if not token[1] and token[0] in _READ_SEPARATORS:
            commands.append([])
        else:
            commands[-1].append(token)
    return all(
        _is_hookspath_read_command(command) or _is_read_only_command(command)
        for command in commands
    )


def _only_reads(command: str, search_path: str) -> bool:
    """True if ``command`` consists only of reads, by five tests in turn.

    (a) Its characters are all in :data:`_READ_COMMAND_CHARS`. (b) Each line
    lexes on its own, as :func:`_lex` lexes it, so no quote or escape runs
    across a line end and both readings give the same commands. (c, d) Each
    line's tokens are plain, quoted from :data:`_QUOTED_CHARS`, one of
    :data:`_READ_SEPARATORS` or of :data:`_READ_REDIRECTIONS`, and its commands
    are each the read in its grammar or a word of :data:`_READ_ONLY_WORDS`.
    (e) Every entry of ``search_path``, the hook's own ``PATH``, is absolute,
    so a ``cd`` cannot change what a program name runs.
    """
    if not set(command) <= _READ_COMMAND_CHARS:
        return False
    for line in command.split("\n"):
        tokens = _tagged_tokens(line)
        if tokens is None or not _line_only_reads(tokens):
            return False
    return all(os.path.isabs(entry) for entry in search_path.split(os.pathsep))


def _match_hook_evasion(command: str, search_path: str = "") -> tuple[str, str] | None:
    """Return (category, reason) for the first hook-evasion pattern matched.

    A read of ``core.hooksPath`` is left out of the table only where the whole
    command passes :func:`_only_reads` against ``search_path``; elsewhere it
    is judged as every other argv is. The default, an empty ``PATH``, fails
    that test, so a caller that names no ``PATH`` gets today's verdict.
    """
    withheld = _hookspath_read if _only_reads(command, search_path) else None
    return _first_rule(command, _EVASION_RULES, withheld)


# ---------------------------------------------------------------------------
# Stopping a gate by name (OS#580).
# ---------------------------------------------------------------------------

_KILL_BY_NAME = frozenset({"pkill", "killall"})
# What every worktree's gate is called. Square brackets are dropped before the
# search, because ``[p]ytest`` is how a pattern is written to miss its own shell.
_GATE_NAME = re.compile(r"\b(?:verify|pytest|make|run-local)\b|scripts/ci")
_BRACKETS = str.maketrans("", "", "[]")


def _kills_a_gate_by_name(argv: list[str]) -> bool:
    """``pkill`` / ``killall`` with a gate or a test runner among its arguments."""
    if _command_name(argv) not in _KILL_BY_NAME:
        return False
    return any(_GATE_NAME.search(token.translate(_BRACKETS)) for token in argv[1:])


_GATE_KILL_RULES: tuple[tuple[str, object, str], ...] = (
    ("pkill/killall of a gate", _any_argv(_kills_a_gate_by_name),
     "matches every worktree's gate on this machine, another agent's included"),
)


def _match_gate_kill(command: str) -> tuple[str, str] | None:
    """(category, reason) when ``command`` stops a gate or a test runner by its name."""
    return _first_rule(command, _GATE_KILL_RULES)


def _gate_kill_message(category: str, reason: str, command: str) -> str:
    """The refusal, with the form that stops only the caller's own process."""
    return (
        "STOPPING A GATE BY NAME — blocked (OS#580)\n\n"
        f"Command: {command.strip()}\n"
        f"Pattern: {category}\n"
        f"Reason: This {reason}.\n\n"
        "Stop your own process by PID: `readlink /proc/<pid>/cwd` must print your "
        "own worktree, then `kill <pid>`."
    )


def _deny_message(category: str, reason: str, command: str) -> str:
    """Human-readable hard-block explanation surfaced with the deny decision."""
    return (
        "HOOK-EVASION / SECRET-STAGING — hard blocked (estate invariant I-3)\n\n"
        f"Command: {command.strip()}\n"
        f"Pattern: {category}\n"
        f"Reason: This {reason}.\n\n"
        "I-3: a dispatch agent never bypasses git hooks and never blind-stages "
        "the tree. This is not an ask you can approve — remove the bypass flag "
        "and stage explicit, non-secret paths instead."
    )


def _emit_deny(reason: str) -> None:
    """Emit a ``deny`` PreToolUse permission decision on stdout and exit 0."""
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
    sys.stdout.write(json.dumps(output))
    sys.exit(0)


def _ask_message(category: str, risk: str, command: str) -> str:
    """Human-readable risk explanation surfaced with the ask prompt."""
    return (
        "DESTRUCTIVE COMMAND — confirmation required\n\n"
        f"Command: {command.strip()}\n"
        f"Pattern: {category}\n"
        f"Risk: This {risk}.\n\n"
        "careful.md is a confirm gate: review the command and approve only if "
        "the destruction is intended. Safe alternatives or a narrower scope are "
        "often available. Full rule: shared/skills/careful.md"
    )


def _emit_ask(reason: str) -> None:
    """Emit an ``ask`` PreToolUse permission decision on stdout and exit 0."""
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": reason,
        }
    }
    sys.stdout.write(json.dumps(output))
    sys.exit(0)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return 0  # unparseable input → do not block
    if not isinstance(event, dict):
        return 0
    if event.get("tool_name") != "Bash":
        return 0
    command = (event.get("tool_input") or {}).get("command", "") or ""
    if not command:
        return 0

    # Class 1 first — hook evasion is a hard ``deny`` and must never be
    # downgradable to a class-2 ``ask``.
    evasion = _match_hook_evasion(command, os.environ.get("PATH", ""))
    if evasion is not None:
        category, reason = evasion
        _emit_deny(_deny_message(category, reason, command))
        return 0  # _emit_deny exits; unreachable, kept for type clarity

    # Before the ``ask`` tier, so a destructive match cannot soften this deny.
    gate_kill = _match_gate_kill(command)
    if gate_kill is not None:
        _emit_deny(_gate_kill_message(*gate_kill, command))
        return 0  # _emit_deny exits; unreachable, kept for type clarity

    hit = _match(command, _scratch_scope(event, os.environ), os.environ.get("PATH", ""))
    if hit is None:
        return 0
    category, risk = hit
    _emit_ask(_ask_message(category, risk, command))
    return 0  # _emit_ask exits; unreachable, kept for type clarity


if __name__ == "__main__":
    sys.exit(main())
