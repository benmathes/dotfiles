"""Tests for project_behavioral_rules.py, the SessionStart hook that puts a
project's .claude/hooks/*.md into the session's context, in parts that each
reach the model whole.

Run from anywhere (-B keeps __pycache__ out of the dotfiles):
    python3 -B -m unittest discover -s ~/coding/dotfiles/claude/hooks -p 'test_*.py'
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "project_behavioral_rules.py"
sys.path.insert(0, str(HERE))

import project_behavioral_rules as hook  # noqa: E402

OWN_HOOKS = {
    "hooks": {
        "PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 .claude/hooks/dispatch.py pre-tool-use"}]}
        ]
    }
}


def rule(name: str, words: int = 40) -> str:
    body = " ".join(f"{name}-word{i}" for i in range(words))
    return f"- **{name}.** {body}\n\n  Why: {name} went wrong once.\n\n"


class ProjectBehavioralRulesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="project-rules-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)

    def project(self, name: str, rules: dict[str, str] | None = None, settings: dict[str, object] | None = None, git: bool = False) -> Path:
        directory = self.root / name
        (directory / ".claude").mkdir(parents=True)
        if rules:
            (directory / ".claude" / "hooks").mkdir()
            for file_name, text in rules.items():
                (directory / ".claude" / "hooks" / file_name).write_text(text)
        for file_name, content in (settings or {}).items():
            text = content if isinstance(content, str) else json.dumps(content)
            (directory / ".claude" / file_name).write_text(text)
        if git:
            subprocess.run(["git", "init", "-q", str(directory)], check=True)
        return directory

    def run_slot(self, launch: Path, slot: object) -> subprocess.CompletedProcess:
        environment = dict(os.environ, CLAUDE_PROJECT_DIR=str(launch))
        payload = json.dumps({"session_id": "test", "hook_event_name": "SessionStart", "source": "startup"})
        return subprocess.run(
            [sys.executable, "-I", str(HOOK), str(slot)],
            input=payload, capture_output=True, text=True, cwd=str(launch), env=environment, timeout=30,
        )

    def outputs(self, launch: Path) -> list[str]:
        results = [self.run_slot(launch, slot) for slot in range(1, hook.SLOTS + 1)]
        for result in results:
            self.assertEqual((result.returncode, result.stderr), (0, ""))
        return [result.stdout for result in results]

    def test_a_project_with_no_hooks_of_its_own_gets_its_rule_files_whole_in_the_first_slot(self):
        text = "# Before committing\n\n" + rule("alpha") + rule("beta")
        launch = self.project("plain", {"pre-commit.md": text})
        outputs = self.outputs(launch)
        self.assertIn("=== .claude/hooks/pre-commit.md ===\n" + text, outputs[0])
        self.assertIn("part 1 of 1", outputs[0])
        self.assertIn(str(launch / ".claude" / "hooks"), outputs[0])
        self.assertEqual(outputs[1:], [""] * (hook.SLOTS - 1))

    def test_settings_that_configure_no_hook_do_not_stop_the_rules(self):
        for name, settings in (
            ("permissions-only", {"settings.json": {"permissions": {"allow": ["Read"]}}}),
            ("empty-hooks", {"settings.local.json": {"hooks": {}}}),
        ):
            with self.subTest(name):
                launch = self.project(name, {"pre-run.md": "# Before running\n\n" + rule("gamma")}, settings)
                self.assertIn(rule("gamma"), self.outputs(launch)[0])

    def test_a_project_that_wires_its_own_hooks_is_left_alone(self):
        for name, settings in (
            ("settings-json", {"settings.json": OWN_HOOKS}),
            ("settings-local-json", {"settings.local.json": OWN_HOOKS}),
            ("unreadable-settings", {"settings.json": "{ not json"}),
            ("settings-not-an-object", {"settings.json": "[]"}),
        ):
            with self.subTest(name):
                launch = self.project(name, {"pre-commit.md": "# Before committing\n\n" + rule("delta")}, settings)
                self.assertEqual(set(self.outputs(launch)), {""})

    def test_a_session_started_below_the_top_of_a_checkout_gets_the_checkout_rules(self):
        text = "# Before committing\n\n" + rule("epsilon")
        top = self.project("checkout", {"pre-commit.md": text}, git=True)
        below = top / "research" / "scripts"
        below.mkdir(parents=True)
        self.assertIn(text, self.outputs(below)[0])

    def test_below_a_checkout_that_wires_its_own_hooks_nothing_is_printed(self):
        # exoskeleton: its dispatch.py delivers each rule at its moment. A
        # session started in a subdirectory, where Claude Code loads no project
        # settings, must not get all ~50 files at session start instead.
        top = self.project("dispatcher", {"pre-commit.md": "# Before committing\n\n" + rule("zeta")}, {"settings.json": OWN_HOOKS}, git=True)
        below = top / "deploy-surfaces" / "web"
        below.mkdir(parents=True)
        self.assertEqual(set(self.outputs(below)), {""})

    def test_a_nested_project_that_wires_its_own_hooks_is_left_alone(self):
        top = self.project("outer", {"pre-commit.md": "# Before committing\n\n" + rule("eta")}, git=True)
        nested = top / "deploy-surfaces" / "mcp"
        (nested / ".claude").mkdir(parents=True)
        (nested / ".claude" / "settings.json").write_text(json.dumps(OWN_HOOKS))
        self.assertEqual(set(self.outputs(nested)), {""})

    def test_a_project_without_rule_files_prints_nothing(self):
        self.assertEqual(set(self.outputs(self.project("empty"))), {""})

    def test_rules_longer_than_a_part_are_cut_between_rules_and_every_rule_arrives_once(self):
        commit_rules = [rule(f"commit{i}") for i in range(30)]
        merge_rules = [rule(f"merge{i}") for i in range(12)]
        files = {
            "pre-commit.md": "# Before committing\n\n" + "".join(commit_rules),
            "pre-merge.md": "# Before merging any PR\n\n" + "".join(merge_rules) + "# After the last merge\n\n" + rule("cleanup"),
            "pre-run.md": "# Before running a job against live data\n\n" + rule("run"),
        }
        outputs = [output for output in self.outputs(self.project("long", files)) if output]
        self.assertGreaterEqual(len(outputs), 3)
        for number, output in enumerate(outputs, start=1):
            self.assertLessEqual(len(output.encode("utf-8")), hook.PART_LIMIT)
            self.assertIn(f"part {number} of {len(outputs)}", output)
        for text in commit_rules + merge_rules + [rule("cleanup"), rule("run")]:
            self.assertEqual(sum(text in output for output in outputs), 1, text[:30])
        # A heading stays with the rule under it, and a part that goes on with a
        # file says so.
        self.assertEqual(sum("# Before committing\n\n" + commit_rules[0] in output for output in outputs), 1)
        self.assertEqual(sum("# After the last merge\n\n" + rule("cleanup") in output for output in outputs), 1)
        self.assertTrue(any("=== .claude/hooks/pre-commit.md (continued) ===" in output for output in outputs))

    def test_a_rule_longer_than_a_part_is_cut_between_lines_and_nothing_is_lost(self):
        lines = [f"  line {i:04d} of the long rule's reasons, which go on.\n" for i in range(400)]
        launch = self.project("one-long", {"pre-commit.md": "# Before committing\n\n- **One long rule.**\n" + "".join(lines)})
        outputs = [output for output in self.outputs(launch) if output]
        self.assertGreaterEqual(len(outputs), 2)
        for output in outputs:
            self.assertLessEqual(len(output.encode("utf-8")), hook.PART_LIMIT)
        for line in lines:
            self.assertEqual(sum(line in output for output in outputs), 1, line)

    def test_rules_beyond_the_last_slot_are_named_for_the_session_to_read(self):
        names = ("alpha", "beta", "gamma", "delta")
        rules = {name: [rule(f"{name}{i}") for i in range(20)] for name in names}
        files = {f"pre-{name}.md": f"# Before {name}\n\n" + "".join(rules[name]) for name in names}
        outputs = self.outputs(self.project("too-long", files))
        self.assertTrue(all(outputs))
        delivered, note = outputs[:-1], outputs[-1]
        self.assertLessEqual(len(note.encode("utf-8")), hook.PART_LIMIT)
        self.assertIn("did not fit", note)
        for name in names:
            missing = [text for text in rules[name] if not any(text in output for output in delivered)]
            for text in rules[name]:
                self.assertLessEqual(sum(text in output for output in delivered), 1)
            self.assertEqual(f".claude/hooks/pre-{name}.md" in note, bool(missing), name)

    def test_parts_are_measured_in_bytes_so_non_ascii_rules_still_fit(self):
        wide = [f"- **Rule {i}, with dashes \u2014 and \U0001f534.** " + "\u2014 " * 300 + "\n\n" for i in range(12)]
        launch = self.project("wide", {"pre-merge.md": "# Before merging\n\n" + "".join(wide)})
        outputs = [output for output in self.outputs(launch) if output]
        self.assertGreaterEqual(len(outputs), 2)
        for output in outputs:
            self.assertLessEqual(len(output.encode("utf-8")), hook.PART_LIMIT)
        for text in wide:
            self.assertEqual(sum(text in output for output in outputs), 1)

    def test_a_slot_outside_the_configured_ones_prints_nothing(self):
        launch = self.project("slots", {"pre-commit.md": "# Before committing\n\n" + rule("theta")})
        for slot in ("0", str(hook.SLOTS + 1), "x", ""):
            with self.subTest(slot=slot):
                result = self.run_slot(launch, slot)
                self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_a_file_cut_into_its_rules_joins_back_into_the_file(self):
        text = "# Before committing\n\n" + rule("a") + "a loose line\n" + rule("b") + "# Second\n\n- plain rule\n  goes on\n"
        self.assertEqual("".join(hook.units(text)), text)


if __name__ == "__main__":
    unittest.main()
