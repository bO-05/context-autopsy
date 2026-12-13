#!/usr/bin/env python3
"""Offline tests validating the ready-to-copy GitHub Action workflow, quickstart
CLI flags, and end-to-end --baseline/--sarif/--repro CI exit behavior.

Standard library only (uses PyYAML if present, plus strict stdlib validation).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / "examples" / "github-action" / "context-autopsy.yml"
WORKFLOW_README = ROOT / "examples" / "github-action" / "README.md"
README = ROOT / "README.md"


def _cli_help_flags() -> set[str]:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "context_autopsy.py"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    return set(re.findall(r"--[a-z][a-z0-9-]*", proc.stdout))


def _extract_flags_from_cli_commands(text: str) -> set[str]:
    """Extract --flags passed specifically to context_autopsy.py invocations."""
    flags: set[str] = set()
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if "context_autopsy.py" in lines[i]:
            cmd = lines[i]
            while cmd.rstrip().endswith("\\") and i + 1 < len(lines):
                i += 1
                cmd += " " + lines[i]
            cmd = re.sub(r"\s+#.*$", "", cmd)
            # Only inspect shell segments that actually invoke context_autopsy.py
            for seg in re.split(r"&&|\|\||;", cmd):
                if "context_autopsy.py" in seg:
                    after = seg.split("context_autopsy.py", 1)[1]
                    flags.update(re.findall(r"--[a-z][a-z0-9-]*", after))
        i += 1
    return flags


def _stdlib_validate_workflow_yaml(text: str) -> None:
    """Strict structural YAML sanity check when PyYAML is not installed."""
    assert "\t" not in text, "YAML must not contain tab indentation"
    top_keys = [
        m.group(1)
        for m in re.finditer(r"^([a-zA-Z0-9_-]+):\s*", text, re.M)
    ]
    for required in ("name", "on", "permissions", "jobs"):
        assert required in top_keys, f"Missing top-level YAML key: {required}"
    # Check balanced double quotes on non-block lines
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(("run:", "echo ", "BASELINE_ARGS=")):
            continue
        assert stripped.count('"') % 2 == 0, f"Unbalanced quotes at line {lineno}: {line}"


class TestGitHubActionAndQuickstart(unittest.TestCase):
    def test_workflow_yaml_parses_and_contains_required_ci_steps(self) -> None:
        self.assertTrue(WORKFLOW.is_file(), f"Missing {WORKFLOW}")
        self.assertTrue(WORKFLOW_README.is_file(), f"Missing {WORKFLOW_README}")
        raw = WORKFLOW.read_text(encoding="utf-8")
        _stdlib_validate_workflow_yaml(raw)

        try:
            import yaml  # type: ignore
        except ImportError:
            yaml = None
        if yaml is not None:
            parsed = yaml.safe_load(raw)
            self.assertIsInstance(parsed, dict)
            # PyYAML YAML 1.1 loads bare `on:` as boolean True
            on_block = parsed.get("on", parsed.get(True))
            self.assertIsInstance(on_block, dict)
            self.assertIn("pull_request", on_block)
            self.assertIn("release", on_block)
            self.assertIn("jobs", parsed)
            self.assertIn("audit", parsed["jobs"])
            steps = parsed["jobs"]["audit"]["steps"]
            self.assertGreaterEqual(len(steps), 5)

        self.assertIn("secrets.SUBQ_API_KEY", raw)
        self.assertIn("github/codeql-action/upload-sarif@v3", raw)
        self.assertIn("actions/upload-artifact@v4", raw)
        self.assertIn("--baseline autopsy-baseline.json", raw)
        self.assertIn("--sarif autopsy-out/sarif.json", raw)
        self.assertIn("--repro", raw)
        self.assertIn("--max-cost", raw)
        self.assertIn("autopsy-out/verified.json", raw)

    def test_workflow_and_readme_cli_flags_match_real_help(self) -> None:
        valid_flags = _cli_help_flags()
        for label, path in (
            ("workflow YAML", WORKFLOW),
            ("workflow README", WORKFLOW_README),
            ("top-level README", README),
        ):
            used = _extract_flags_from_cli_commands(path.read_text(encoding="utf-8"))
            self.assertTrue(used, f"Expected CLI flags in {label}")
            unknown = sorted(used - valid_flags)
            self.assertEqual(
                unknown,
                [],
                f"{label} references unknown CLI flag(s) {unknown}; valid={sorted(valid_flags)}",
            )

    def test_ci_baseline_sarif_exit_codes_match_workflow_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out1 = Path(td) / "out1"
            out2 = Path(td) / "out2"
            base_cmd = [
                sys.executable,
                str(ROOT / "context_autopsy.py"),
                str(ROOT / "examples" / "sample-corpus"),
                "--mock",
                str(ROOT / "examples" / "sample_mock_findings.json"),
                "--repro",
            ]
            # Run 1: seed baseline + SARIF
            r1 = subprocess.run(
                base_cmd + ["--sarif", str(out1 / "sarif.json"), "--out", str(out1)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertTrue((out1 / "sarif.json").is_file())
            self.assertTrue((out1 / "verified.json").is_file())
            self.assertTrue((out1 / "repro_results.json").is_file())

            # Run 2 against same baseline -> exit 0 (no new contradictions)
            r2 = subprocess.run(
                base_cmd
                + [
                    "--baseline",
                    str(out1 / "verified.json"),
                    "--fail-on",
                    "medium",
                    "--sarif",
                    str(out2 / "sarif.json"),
                    "--out",
                    str(out2),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)

            # Run 3 against empty baseline -> exit 1 (new contradictions >= medium)
            empty_base = Path(td) / "empty_baseline.json"
            empty_base.write_text(json.dumps({"verified": []}), encoding="utf-8")
            r3 = subprocess.run(
                base_cmd
                + [
                    "--baseline",
                    str(empty_base),
                    "--fail-on",
                    "medium",
                    "--out",
                    str(Path(td) / "out3"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r3.returncode, 1, f"Expected exit 1, got {r3.returncode}: {r3.stdout}")

    def test_readme_and_demo_have_usefulness_sections_and_honest_limits(self) -> None:
        readme_text = README.read_text(encoding="utf-8")
        self.assertIn("## Quickstart (one command on your folder)", readme_text)
        self.assertIn("## Who uses this, for what job", readme_text)
        self.assertIn("**Honest limits:**", readme_text)
        self.assertIn("examples/github-action/context-autopsy.yml", readme_text)

        docs_html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        story_pos = docs_html.find('class="story-section"')
        lens_pos = docs_html.find('id="lens-playground"')
        viz_pos = docs_html.find('id="viz-playground"')
        use_pos = docs_html.find('id="who-uses-this"')
        ledger_pos = docs_html.find("<h2>The ledger</h2>")
        self.assertTrue(0 < story_pos < lens_pos < viz_pos < use_pos < ledger_pos)
        self.assertIn("Who uses this, for what job", docs_html)
        self.assertIn("Honest limits:", docs_html)
        self.assertIn("No hosted version is included", docs_html)


if __name__ == "__main__":
    unittest.main()
