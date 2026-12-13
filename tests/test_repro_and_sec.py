"""Offline unit tests for sandboxed repro execution (repro.py) and SEC EDGAR cleaner/ablation (sec_corpus.py)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import context_autopsy
import repro
import sec_corpus


class ReproSafetyAndSandboxTests(unittest.TestCase):
    def test_static_gate_rejects_network_subprocess_and_writes(self):
        bad_scripts = [
            "import socket\nsocket.socket()",
            "import urllib.request\nurllib.request.urlopen('https://example.com')",
            "import subprocess\nsubprocess.run(['ls'])",
            "import os\nos.system('id')",
            "open('x.txt', 'w').write('hi')",
            "from pathlib import Path\nPath('x.txt').write_text('hi')",
            "import requests\nprint('hi')",
            "eval('1+1')",
        ]
        for sc in bad_scripts:
            ok, reasons = repro.validate_repro_script(sc)
            self.assertFalse(ok, f"expected static gate rejection for: {sc}")
            self.assertTrue(reasons)

    def test_sandbox_confirms_numeric_code_vs_docs_and_strips_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "rdb.py").write_text("DEFAULT_PORT = 6899\n", encoding="utf-8")
            (root / "guide.rst").write_text("Default base port is 6900.\n", encoding="utf-8")

            report = {
                "verified": [
                    {
                        "finding": {
                            "claim": "Doc says 6900, code sets 6899",
                            "severity": "medium",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "guide.rst", "line": 1, "quote": "Default base port is 6900."},
                                {"path": "rdb.py", "line": 1, "quote": "DEFAULT_PORT = 6899"},
                            ],
                        }
                    },
                    {
                        "finding": {
                            "claim": "Prose-only conflict between two docs",
                            "severity": "low",
                            "contradiction_type": "status_conflict",
                            "citations": [
                                {"path": "guide.rst", "line": 1, "quote": "Default base port is 6900."},
                                {"path": "notes.md", "line": 1, "quote": "Deprecated"},
                            ],
                        }
                    },
                ]
            }
            summary = repro.run_repros_for_report(report, root)
            self.assertEqual(summary["counts"]["repro-confirmed"], 1)
            self.assertEqual(summary["counts"]["not-runnable"], 1)
            self.assertEqual(summary["counts"]["repro-failed"], 0)
            self.assertIn("REPRO_CONFIRMED:", summary["results"][0]["stdout"])

            # Verify stripped env: SUBQ_API_KEY must never leak into sandbox.
            env_probe = (
                "import os\n"
                "assert 'SUBQ_API_KEY' not in os.environ\n"
                "print('REPRO_CONFIRMED: env clean')\n"
            )
            res = repro.run_repro_script(env_probe, root)
            self.assertEqual(res["status"], "repro-confirmed")

    def test_sandbox_confirms_cross_repo_missing_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            flask_dir = base / "flask"
            wz_dir = base / "werkzeug"
            (flask_dir / "docs").mkdir(parents=True)
            (wz_dir / "src" / "werkzeug" / "datastructures").mkdir(parents=True)
            (flask_dir / "docs" / "sub.rst").write_text(
                "from werkzeug.datastructures import ImmutableOrderedMultiDict\n",
                encoding="utf-8",
            )
            (wz_dir / "CHANGES.rst").write_text(
                "- OrderedMultiDict and ImmutableOrderedMultiDict are removed.\n",
                encoding="utf-8",
            )
            (wz_dir / "src" / "werkzeug" / "__init__.py").write_text("", encoding="utf-8")
            (wz_dir / "src" / "werkzeug" / "datastructures" / "__init__.py").write_text(
                "class MultiDict:\n    pass\n", encoding="utf-8"
            )
            report = {
                "verified": [
                    {
                        "finding": {
                            "claim": "Flask docs import removed ImmutableOrderedMultiDict",
                            "severity": "medium",
                            "contradiction_type": "status_conflict",
                            "citations": [
                                {
                                    "path": "flask/docs/sub.rst",
                                    "line": 1,
                                    "quote": "from werkzeug.datastructures import ImmutableOrderedMultiDict",
                                },
                                {
                                    "path": "werkzeug/CHANGES.rst",
                                    "line": 1,
                                    "quote": "ImmutableOrderedMultiDict are removed.",
                                },
                            ],
                        }
                    }
                ]
            }
            summary = repro.run_repros_for_report(
                report, {"flask": flask_dir, "werkzeug": wz_dir}
            )
            self.assertEqual(summary["counts"]["repro-confirmed"], 1)
            self.assertIn("REPRO_CONFIRMED:", summary["results"][0]["stdout"])

    def test_sandbox_enforces_wall_timeout_and_readonly_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            slow = "import time\ntime.sleep(5)\nprint('REPRO_CONFIRMED: too slow')\n"
            res = repro.run_repro_script(slow, root, wall_timeout_s=1)
            self.assertEqual(res["status"], "repro-failed")
            self.assertIn("wall-time", res["reason"])

            # Dynamic open mode bypasses static check but must be blocked at runtime.
            sneaky_write = (
                "m = 'w'\n"
                "open('escape.txt', m).write('bad')\n"
                "print('REPRO_CONFIRMED: escaped')\n"
            )
            res2 = repro.run_repro_script(sneaky_write, root)
            self.assertEqual(res2["status"], "repro-failed")
            self.assertIn("PermissionError", res2["stderr"])

    def test_cli_repro_flag_writes_repro_results_and_sarif(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo = base / "proj"
            repo.mkdir()
            (repo / "detector.py").write_text("THRESHOLD = 5.0\n", encoding="utf-8")
            (repo / "methods.md").write_text("Acceptance threshold is 8.0.\n", encoding="utf-8")
            mock_file = base / "mock.json"
            mock_file.write_text(json.dumps({
                "findings": [{
                    "claim": "Methods say 8.0, detector uses 5.0.",
                    "severity": "high",
                    "contradiction_type": "code_vs_docs",
                    "tic_id": None,
                    "entity_id": None,
                    "citations": [
                        {"path": "methods.md", "line": 1, "quote": "Acceptance threshold is 8.0."},
                        {"path": "detector.py", "line": 1, "quote": "THRESHOLD = 5.0"},
                    ],
                }],
                "audit_summary": "test",
            }))
            out = base / "out"
            rc = context_autopsy.main([
                str(repo), "--mock", str(mock_file), "--repro", "--sarif", "--out", str(out)
            ])
            self.assertEqual(rc, 0)
            rr = json.loads((out / "repro_results.json").read_text())
            self.assertEqual(rr["counts"]["repro-confirmed"], 1)
            sarif = json.loads((out / "sarif.json").read_text())
            self.assertEqual(
                sarif["runs"][0]["results"][0]["properties"]["repro_status"],
                "repro-confirmed",
            )

    def test_bwrap_probe_failure_falls_back_to_restricted_subprocess(self):
        real_run = subprocess.run

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "bwrap":
                return subprocess.CompletedProcess(
                    cmd,
                    1,
                    stdout="",
                    stderr="bwrap: loopback: Failed RTM_NEWADDR: No child processes\n",
                )
            return real_run(cmd, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            (root / "rdb.py").write_text("DEFAULT_PORT = 6899\n", encoding="utf-8")
            (root / "guide.rst").write_text("Default base port is 6900.\n", encoding="utf-8")
            report = {
                "verified": [{
                    "finding": {
                        "claim": "Doc says 6900, code sets 6899",
                        "severity": "medium",
                        "contradiction_type": "code_vs_docs",
                        "citations": [
                            {"path": "guide.rst", "line": 1, "quote": "Default base port is 6900."},
                            {"path": "rdb.py", "line": 1, "quote": "DEFAULT_PORT = 6899"},
                        ],
                    }
                }]
            }
            repro.reset_bwrap_probe_cache()
            try:
                with mock.patch("repro.shutil.which", return_value="/usr/bin/bwrap"), \
                     mock.patch("repro.subprocess.run", side_effect=fake_run):
                    summary = repro.run_repros_for_report(report, root)
            finally:
                repro.reset_bwrap_probe_cache()

            self.assertEqual(summary["counts"]["repro-confirmed"], 1)
            self.assertTrue(summary["bwrap_available"])
            self.assertFalse(summary["bwrap_usable"])
            self.assertEqual(summary["isolation_mode"], "restricted-subprocess")
            self.assertIn("Failed RTM_NEWADDR", summary["bwrap_fallback_reason"] or "")
            self.assertEqual(summary["results"][0]["isolation_mode"], "restricted-subprocess")
            self.assertIn("REPRO_CONFIRMED:", summary["results"][0]["stdout"])

    def test_bwrap_runtime_startup_failure_retries_in_restricted_subprocess(self):
        real_run = subprocess.run

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == "bwrap":
                return subprocess.CompletedProcess(
                    cmd,
                    1,
                    stdout="",
                    stderr="bwrap: loopback: Failed RTM_NEWADDR: No child processes\n",
                )
            return real_run(cmd, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = "print('REPRO_CONFIRMED: runtime fallback ok')\n"
            with mock.patch("repro.probe_bwrap", return_value=(True, "")), \
                 mock.patch("repro.subprocess.run", side_effect=fake_run):
                res = repro.run_repro_script(script, root)

            self.assertEqual(res["status"], "repro-confirmed")
            self.assertEqual(res["isolation_mode"], "restricted-subprocess")
            self.assertIn("Failed RTM_NEWADDR", res["bwrap_fallback_reason"] or "")
            self.assertIn("REPRO_CONFIRMED: runtime fallback ok", res["stdout"])

    def test_behavioral_runtime_method_and_default_bool_repros(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mylib"
            pkg = root / "src" / "miniweb"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "response.py").write_text(
                "class Response:\n"
                "    def set_data(self, value: str | bytes) -> None:\n"
                "        self.length = len(value)\n",
                encoding="utf-8",
            )
            (pkg / "mw.py").write_text(
                "class StaticMW:\n"
                "    def __init__(self, app, exports, cache=None):\n"
                "        self.cache = cache\n"
                "    def serve(self):\n"
                "        return dict(conditional=bool(self.cache))\n",
                encoding="utf-8",
            )
            (root / "CHANGES.rst").write_text(
                "- Response.set_data can be passed an iterable or None.\n"
                "- StaticMW enables conditional caching by default.\n",
                encoding="utf-8",
            )
            report = {
                "verified": [
                    {
                        "finding": {
                            "claim": "CHANGES says set_data accepts None/iterable but code calls len(value).",
                            "severity": "high",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "CHANGES.rst", "line": 1, "quote": "Response.set_data can be passed an iterable or None."},
                                {"path": "src/miniweb/response.py", "line": 2, "quote": "def set_data(self, value: str | bytes) -> None:"},
                            ],
                        }
                    },
                    {
                        "finding": {
                            "claim": "CHANGES says conditional caching enabled by default, but cache defaults to None.",
                            "severity": "medium",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "CHANGES.rst", "line": 2, "quote": "StaticMW enables conditional caching by default."},
                                {"path": "src/miniweb/mw.py", "line": 5, "quote": "return dict(conditional=bool(self.cache))"},
                            ],
                        }
                    },
                ]
            }
            summary = repro.run_repros_for_report(report, root)
            self.assertEqual(summary["counts"]["repro-confirmed"], 2)
            self.assertIn("TypeError", summary["results"][0]["stdout"])
            self.assertIn("bool=False", summary["results"][1]["stdout"])

    def test_behavioral_wsgi_middleware_and_duration_unit_and_tuple_repros(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "wslib"
            pkg = root / "src" / "wslib"
            pkg.mkdir(parents=True)
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (pkg / "proxy.py").write_text(
                "class DemoProxy:\n"
                "    '''\n"
                "    - X-Forwarded-Host sets SERVER_NAME and SERVER_PORT.\n"
                "    '''\n"
                "    def __init__(self, app, x_host=0, x_for=0, x_proto=0, x_port=0, x_prefix=0):\n"
                "        self.app = app\n"
                "    def __call__(self, environ, start_response):\n"
                "        return self.app(environ, start_response)\n",
                encoding="utf-8",
            )
            (pkg / "heart.py").write_text(
                "class Heart:\n"
                "    def __init__(self, interval=None):\n"
                "        self.interval = float(interval or 2.0)\n",
                encoding="utf-8",
            )
            (pkg / "tpl.py").write_text(
                "def autoescape(name):\n"
                "    return name.endswith(('.html', '.htm', '.xml', '.svg'))\n",
                encoding="utf-8",
            )
            (root / "CHANGES.rst").write_text(
                "- DemoProxy does not modify SERVER_NAME or SERVER_PORT.\n"
                "Sent every minute, offline after 2 minutes.\n"
                "Extensions: .html, .htm, .xml trigger autoescape.\n",
                encoding="utf-8",
            )
            report = {
                "verified": [
                    {
                        "finding": {
                            "claim": "Proxy docstring claims SERVER_NAME/SERVER_PORT modified.",
                            "severity": "medium",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "CHANGES.rst", "line": 1, "quote": "DemoProxy does not modify SERVER_NAME or SERVER_PORT."},
                                {"path": "src/wslib/proxy.py", "line": 3, "quote": "X-Forwarded-Host sets SERVER_NAME and SERVER_PORT."},
                            ],
                        }
                    },
                    {
                        "finding": {
                            "claim": "Heart interval 2.0s vs every minute.",
                            "severity": "medium",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "CHANGES.rst", "line": 2, "quote": "Sent every minute, offline after 2 minutes."},
                                {"path": "src/wslib/heart.py", "line": 3, "quote": "self.interval = float(interval or 2.0)"},
                            ],
                        }
                    },
                    {
                        "finding": {
                            "claim": "Autoescape tuple includes .svg missing from docs.",
                            "severity": "low",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "CHANGES.rst", "line": 3, "quote": "Extensions: .html, .htm, .xml trigger autoescape."},
                                {"path": "src/wslib/tpl.py", "line": 2, "quote": "return name.endswith(('.html', '.htm', '.xml', '.svg'))"},
                            ],
                        }
                    },
                ]
            }
            summary = repro.run_repros_for_report(report, root)
            self.assertEqual(summary["counts"]["repro-confirmed"], 3)
            self.assertIn("SERVER_NAME", summary["results"][0]["stdout"])
            self.assertIn("[60.0, 120.0]", summary["results"][1]["stdout"])
            self.assertIn("['.svg']", summary["results"][2]["stdout"])

    def test_exception_subclass_and_public_function_count_repros(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "httplib"
            (root / "src").mkdir(parents=True)
            (root / "src" / "adapter.py").write_text(
                "def verify(path):\n    raise OSError('missing cert')\n",
                encoding="utf-8",
            )
            (root / "src" / "api.py").write_text(
                "def request(): pass\ndef get(): pass\ndef options(): pass\ndef head(): pass\n",
                encoding="utf-8",
            )
            (root / "docs.rst").write_text(
                "If you specify a wrong path, you get a SSLError.\n"
                "All functionality is accessed by these 3 methods.\n",
                encoding="utf-8",
            )
            report = {
                "verified": [
                    {
                        "finding": {
                            "claim": "Docs say SSLError, code raises OSError.",
                            "severity": "medium",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "docs.rst", "line": 1, "quote": "If you specify a wrong path, you get a SSLError."},
                                {"path": "src/adapter.py", "line": 2, "quote": "raise OSError('missing cert')"},
                            ],
                        }
                    },
                    {
                        "finding": {
                            "claim": "Docs say 3 methods, api.py defines 4.",
                            "severity": "low",
                            "contradiction_type": "code_vs_docs",
                            "citations": [
                                {"path": "docs.rst", "line": 2, "quote": "All functionality is accessed by these 3 methods."},
                                {"path": "src/api.py", "line": 3, "quote": "def options(): pass"},
                            ],
                        }
                    },
                ]
            }
            summary = repro.run_repros_for_report(report, root)
            self.assertEqual(summary["counts"]["repro-confirmed"], 2)
            self.assertIn("issubclass(OSError, SSLError) == False", summary["results"][0]["stdout"])
            self.assertIn("4 public functions", summary["results"][1]["stdout"])


class SECCorpusTests(unittest.TestCase):
    def test_clean_sec_html_strips_hidden_ixbrl_and_preserves_tables(self):
        sample = """
        <html><head><style>.x{color:red}</style></head><body>
        <ix:header><ix:hidden><span>hidden taxonomy noise 99999</span></ix:hidden></ix:header>
        <div style="display:none">secret hidden div</div>
        <h1>Item 1. Business</h1>
        <p>We operate in four reportable&nbsp;segments.</p>
        <table><tr><th>Year</th><th>Capex ($B)</th></tr><tr><td>2024</td><td>25.0</td></tr></table>
        <p>42</p>
        </body></html>
        """
        cleaned = sec_corpus.clean_sec_html(sample)
        self.assertNotIn("hidden taxonomy noise", cleaned)
        self.assertNotIn("secret hidden div", cleaned)
        self.assertIn("Item 1. Business", cleaned)
        self.assertIn("We operate in four reportable segments.", cleaned)
        self.assertIn("Year | Capex ($B)", cleaned)
        self.assertIn("2024 | 25.0", cleaned)
        self.assertNotIn("\n42\n", "\n" + cleaned)

    def test_sec_generic_queries_have_no_company_names_and_subset_runs(self):
        joined = " ".join(sec_corpus.SEC_GENERIC_QUERIES).lower()
        for forbidden in ("intel", "intc", "boeing", "foundry", "18a", "737"):
            self.assertNotIn(forbidden, joined)
        fake_corpus = (
            '<<<FILE path="TEST-2024-10K.txt" tier="docs" lines="1-3" of="3">>>\n'
            "1|We declared a quarterly cash dividend of $0.50 per share.\n"
            "2|Reportable segments include four operating units.\n"
            "3|Routine filler text.\n"
            '<<<END FILE path="TEST-2024-10K.txt">>>\n'
        )
        subset, stats = sec_corpus.build_bm25_subset_with_queries(
            fake_corpus, sec_corpus.SEC_GENERIC_QUERIES, budget_tokens=5000
        )
        self.assertIn("quarterly cash dividend", subset)
        self.assertEqual(stats["files_covered"], 1)


if __name__ == "__main__":
    unittest.main()
