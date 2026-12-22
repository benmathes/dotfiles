#!/usr/bin/env python3
"""SessionStart hook: puts the launch project's behavioral rules, every
.claude/hooks/*.md, into the session's context, whole.

Wired in ~/.claude/settings.json as SLOTS separate SessionStart hooks,
`python3 -I ~/.claude/hooks/project_behavioral_rules.py <slot>` for slot 1 to
SLOTS. Slot k prints the k-th part of the rules, or nothing when there is none.

Why: the global CLAUDE.md files every "always/never do X when Y" rule of a
repository in its .claude/hooks/*.md. In a repository that wires no hooks of
its own nothing loaded those files (felicis-prod, found 2026-12-15), so a
session read one only when it happened to remember.

Why parts: Claude Code gives the model a hook's output whole only up to 10,000
characters; past that, the model gets a 2,000-character preview and a file
path. Measured 2026-12-15 with a headless session (claude -p
--setting-sources project): a 20,000-character SessionStart output arrived as
a preview, while two 9,000-character outputs from separate hooks both arrived
whole. exoskeleton's .claude/LEARNINGS.md measured the same cap on 2026-11-17.
So the rules are cut into parts of at most PART_LIMIT bytes (bytes, so that
non-ASCII text cannot push a part past the cap however the harness counts).
The cuts fall between rules, never inside one unless a single rule is longer
than a part. Each part names its files and its place ("part 2 of 3"), since
the hooks run in parallel and their outputs may arrive in any order. Rules
past the last slot are named in it, for the session to read itself.

Left alone: a project whose own settings (.claude/settings.json or
settings.local.json, in the launch directory or at the top of its git
checkout) configure any hook delivers its rules itself, and this prints
nothing there. exoskeleton's dispatch.py hands each of its ~50 rule files
(~240 KB) over at the moment it applies, and felicis-mcp and fund-model wire
hooks of their own too. Settings that cannot be read count as configuring
hooks: when in doubt, print nothing.

Tests: python3 -B -m unittest discover -s ~/coding/dotfiles/claude/hooks -p 'test_*.py'
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

# The SessionStart hooks in ~/.claude/settings.json that run this file, one
# per part. Raising it means adding entries there.
SLOTS = 5

# Bytes per part, header included: under the 10,000 characters a hook's output
# may have and still reach the model whole.
PART_LIMIT = 9_000


def size(text: str) -> int:
    return len(text.encode("utf-8"))


def project_directories(launch: Path) -> list[Path]:
    """The launch directory, then the top of its git checkout when different."""
    directories = [launch]
    try:
        top = subprocess.run(
            ["git", "-C", str(launch), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        top = ""
    if top and Path(top).resolve() != launch:
        directories.append(Path(top).resolve())
    return directories


def wires_its_own_hooks(directories: list[Path]) -> bool:
    for directory in directories:
        for name in ("settings.json", "settings.local.json"):
            path = directory / ".claude" / name
            if not path.is_file():
                continue
            try:
                settings = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return True
            if not isinstance(settings, dict) or settings.get("hooks"):
                return True
    return False


def rule_files(directories: list[Path]) -> list[Path]:
    for directory in directories:
        files = sorted((directory / ".claude" / "hooks").glob("*.md"))
        if files:
            return files
    return []


def units(text: str) -> list[str]:
    """A rule file cut into its rules: each top-level list item ("- " at the
    start of a line) with the lines under it. A heading, and anything before a
    file's first rule, stays with the rule that follows it."""
    pieces: list[str] = []
    current: list[str] = []
    has_rule = False
    for line in text.splitlines(keepends=True):
        if has_rule and (line.startswith("- ") or line.startswith("#")):
            pieces.append("".join(current))
            current, has_rule = [], False
        current.append(line)
        has_rule = has_rule or line.startswith("- ")
    if current:
        pieces.append("".join(current))
    return pieces


def fitted(pieces: list[str], limit: int) -> list[str]:
    """The pieces, each longer than limit cut between its lines (and a single
    line longer than limit cut into lengths that fit)."""
    out: list[str] = []
    for piece in pieces:
        if size(piece) <= limit:
            out.append(piece)
            continue
        chunk = ""
        for line in piece.splitlines(keepends=True):
            while size(line) > limit:
                if chunk:
                    out.append(chunk)
                    chunk = ""
                cut = limit // 4  # at most 4 UTF-8 bytes a character
                out.append(line[:cut])
                line = line[cut:]
            if chunk and size(chunk) + size(line) > limit:
                out.append(chunk)
                chunk = ""
            chunk += line
        if chunk:
            out.append(chunk)
    return out


def label(name: str, continued: bool) -> str:
    return f"\n=== .claude/hooks/{name}{' (continued)' if continued else ''} ===\n"


def bodies(files: list[tuple[str, str]], budget: int) -> list[tuple[str, list[str]]]:
    """The rule files packed in order into bodies of at most budget bytes, each
    with the names of the files it carries."""
    packed: list[tuple[str, list[str]]] = []
    body, names = "", []
    for name, text in files:
        placed = False
        for piece in fitted(units(text), budget - size(label(name, True))):
            addition = piece if names and names[-1] == name else label(name, placed) + piece
            if body and size(body) + size(addition) > budget:
                packed.append((body, names))
                body, names = "", []
                addition = label(name, placed) + piece
            body += addition
            if not names or names[-1] != name:
                names.append(name)
            placed = True
    if body:
        packed.append((body, names))
    return packed


def header(directory: Path, number: int, total: int) -> str:
    return (
        f"This repository's checked-in behavioral rules, every .md file in {directory}, "
        f"part {number} of {total}. Each file's heading names the moment its rules apply to.\n"
    )


def overflow_note(directory: Path, names: list[str], total: int) -> str:
    listed, left = "", list(names)
    while left and size(listed) < PART_LIMIT // 2:
        listed += ("" if not listed else ", ") + f".claude/hooks/{left.pop(0)}"
    if left:
        listed += f" and {len(left)} more"
    return (
        f"This repository's checked-in behavioral rules, every .md file in {directory}, "
        f"come to {total} parts, and only {SLOTS - 1} fit in the {SLOTS} loaded at session start. "
        f"These did not fit, wholly or in part: {listed}. "
        "Read them before the moments their headings name.\n"
    )


def parts(directory: Path, files: list[Path]) -> list[str]:
    texts = [(path.name, path.read_text(encoding="utf-8")) for path in files]
    packed = bodies(texts, PART_LIMIT - size(header(directory, 9999, 9999)))
    total = len(packed)
    shown = packed if total <= SLOTS else packed[: SLOTS - 1]
    rendered = [header(directory, number, total) + body for number, (body, _) in enumerate(shown, start=1)]
    if total > SLOTS:
        rest: list[str] = []
        for _, names in packed[SLOTS - 1:]:
            rest.extend(name for name in names if name not in rest)
        rendered.append(overflow_note(directory, rest, total))
    return rendered


def main(argv: list[str]) -> int:
    try:
        slot = int(argv[1])
    except (IndexError, ValueError):
        return 0
    if not 1 <= slot <= SLOTS:
        return 0
    launch = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    try:
        directories = project_directories(launch)
        if wires_its_own_hooks(directories):
            return 0
        files = rule_files(directories)
    except Exception:  # cannot tell whether the project delivers its own rules: leave it alone
        return 0
    if not files:
        return 0
    rendered = parts(files[0].parent, files)
    if slot <= len(rendered):
        sys.stdout.buffer.write(rendered[slot - 1].encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
