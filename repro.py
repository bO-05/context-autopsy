"""Sandboxed Python-only, stdlib-only repro runner for Context Autopsy.

Executes candidate reproduction scripts for verified code findings inside an
isolated sandbox (no network, read-only corpus access, stripped environment
with zero API keys, CPU/memory/file-size resource limits, and wall-time
timeout). Uses bubblewrap (`bwrap`) when available on the host and falls back
to a restricted isolated Python subprocess (`python3 -I` + `resource.setrlimit`
+ runtime network/write/subprocess blocks) elsewhere.

Every finding receives one of three explicit labels:
  - `repro-confirmed`: sandboxed script exited 0 and printed `REPRO_CONFIRMED:`
  - `repro-failed`: sandboxed script failed, timed out, or did not confirm
  - `not-runnable`: non-Python / prose-only finding, no repro script, or
    rejected by the static stdlib-only AST safety gate

Stdlib only.
"""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time

DEFAULT_CPU_LIMIT_S = 5
DEFAULT_WALL_TIMEOUT_S = 10
DEFAULT_MEM_LIMIT_BYTES = 512 * 1024 * 1024  # 512 MiB
DEFAULT_FSIZE_LIMIT_BYTES = 1 * 1024 * 1024  # 1 MiB

# Modules explicitly forbidden in repro scripts (network, subprocesses, FFI,
# filesystem mutation helpers).
FORBIDDEN_MODULES = frozenset({
    "socket", "ssl", "http", "urllib", "ftplib", "smtplib", "poplib",
    "imaplib", "telnetlib", "xmlrpc", "webbrowser", "subprocess",
    "multiprocessing", "ctypes", "pty", "shutil", "venv", "ensurepip",
    "pip", "asyncio", "selectors", "concurrent", "socketserver", "email",
    "ftplib", "nntplib", "fcntl", "termios", "signal", "resource",
})

FORBIDDEN_BUILTINS = frozenset({"eval", "exec", "compile", "__import__", "breakpoint"})

FORBIDDEN_OS_ATTRS = frozenset({
    "system", "popen", "spawnl", "spawnle", "spawnlp", "spawnlpe",
    "spawnv", "spawnve", "spawnvp", "spawnvpe", "execl", "execle",
    "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
    "fork", "forkpty", "kill", "killpg", "remove", "unlink", "rmdir",
    "removedirs", "rename", "mkdir", "makedirs", "chmod",
    "chown", "link", "symlink", "truncate", "utime", "putenv", "unsetenv",
})
FORBIDDEN_OS_ONLY_ATTRS = frozenset({"replace"})

_WRITE_MODES = frozenset({"w", "a", "x", "+"})

# Safe stdlib set (computed from the running interpreter's stdlib minus
# forbidden modules).
ALLOWED_STDLIB_MODULES: frozenset[str] = (
    frozenset(getattr(sys, "stdlib_module_names", ())) - FORBIDDEN_MODULES
)


def _norm_path(path: str) -> str:
    return str(path or "").replace("\\", "/").lstrip("./")


def validate_repro_script(
    script: str,
    *,
    allowed_local_roots: set[str] | None = None,
) -> tuple[bool, list[str]]:
    """Static AST safety gate: Python-only, stdlib-only (plus optional
    explicit read-only local package prefixes), no network/subprocess/writes."""
    reasons: list[str] = []
    if not isinstance(script, str) or not script.strip():
        return False, ["empty repro script"]
    if len(script) > 32_000:
        return False, ["repro script exceeds 32,000 char safety limit"]
    try:
        tree = ast.parse(script)
    except SyntaxError as exc:
        return False, [f"syntax error: {exc.msg} (line {exc.lineno})"]

    local_ok = allowed_local_roots or set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in FORBIDDEN_MODULES:
                    reasons.append(f"forbidden import: {alias.name}")
                elif top not in ALLOWED_STDLIB_MODULES and top not in local_ok:
                    reasons.append(f"non-stdlib import not allowed: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                reasons.append("relative import not allowed in repro script")
                continue
            mod = node.module or ""
            top = mod.split(".")[0]
            if top in FORBIDDEN_MODULES:
                reasons.append(f"forbidden import: {mod}")
            elif top not in ALLOWED_STDLIB_MODULES and top not in local_ok:
                reasons.append(f"non-stdlib import not allowed: {mod}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_BUILTINS:
                    reasons.append(f"forbidden builtin call: {node.func.id}")
                elif node.func.id == "open":
                    # Reject explicit write/append/create modes statically.
                    mode_arg = None
                    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                        mode_arg = str(node.args[1].value)
                    for kw in node.keywords:
                        if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                            mode_arg = str(kw.value.value)
                    if mode_arg and any(ch in _WRITE_MODES for ch in mode_arg):
                        reasons.append(f"write mode forbidden in open(): {mode_arg!r}")
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr in FORBIDDEN_OS_ATTRS:
                    reasons.append(f"forbidden call attribute: .{node.func.attr}()")
                elif (node.func.attr in FORBIDDEN_OS_ONLY_ATTRS
                      and isinstance(node.func.value, ast.Name)
                      and node.func.value.id == "os"):
                    reasons.append(f"forbidden os call: os.{node.func.attr}()")
                elif node.func.attr in ("write_text", "write_bytes", "unlink", "rmdir", "mkdir"):
                    reasons.append(f"filesystem mutation call forbidden: .{node.func.attr}()")

    return (len(reasons) == 0), reasons


def _sandbox_bootstrap(
    script_path: str,
    corpus_map: dict[str, str],
    sys_path_ro: list[str],
    cpu_limit_s: int,
    mem_limit_bytes: int,
    fsize_limit_bytes: int,
) -> str:
    """Build an isolated Python bootstrap that enforces resource limits and
    blocks network, subprocess, and write operations before running the repro."""
    return textwrap.dedent(f"""\
        import builtins
        import io
        import json
        import os
        import resource
        import socket
        import subprocess
        import sys
        import urllib.request

        # 1. OS resource limits (best-effort where kernel allows).
        for _lim, _val in [
            (resource.RLIMIT_CPU, ({cpu_limit_s}, {cpu_limit_s})),
            (resource.RLIMIT_FSIZE, ({fsize_limit_bytes}, {fsize_limit_bytes})),
        ]:
            try:
                resource.setrlimit(_lim, _val)
            except (OSError, ValueError):
                pass
        try:
            _cur_soft, _cur_hard = resource.getrlimit(resource.RLIMIT_AS)
            _target = {mem_limit_bytes}
            if _cur_hard == resource.RLIM_INFINITY or _target <= _cur_hard:
                resource.setrlimit(resource.RLIMIT_AS, (_target, _target))
        except (OSError, ValueError):
            pass

        # 2. Block network and subprocesses at the Python runtime layer.
        def _blocked(*_a, **_kw):
            raise PermissionError("blocked by Context Autopsy repro sandbox")

        socket.socket = _blocked
        socket.create_connection = _blocked
        urllib.request.urlopen = _blocked
        subprocess.Popen = _blocked
        subprocess.run = _blocked
        os.system = _blocked
        os.popen = _blocked

        # 3. Enforce read-only file access on open().
        _orig_open = builtins.open
        _orig_io_open = io.open
        _WRITE_CHARS = set("wax+")

        def _ro_open(file, mode="r", *args, **kwargs):
            if any(c in _WRITE_CHARS for c in str(mode)):
                raise PermissionError(f"read-only sandbox: open mode {{mode!r}} blocked")
            return _orig_open(file, mode, *args, **kwargs)

        builtins.open = _ro_open
        io.open = _ro_open

        # 4. Expose read-only corpus root map and optional read-only sys.path.
        os.environ["CORPUS_ROOTS_JSON"] = {json.dumps(json.dumps(corpus_map))}
        for _p in {json.dumps(sys_path_ro)}:
            if _p not in sys.path:
                sys.path.insert(0, _p)

        # 5. Execute the validated repro script in a clean module namespace.
        with _orig_open({json.dumps(script_path)}, "r", encoding="utf-8") as _fh:
            _src = _fh.read()
        _ns = {{"__name__": "__main__", "__file__": {json.dumps(script_path)}}}
        exec(compile(_src, {json.dumps(script_path)}, "exec"), _ns)
    """)


def _resolve_corpus_map(corpus_root: Path | dict[str, Path]) -> dict[str, Path]:
    if isinstance(corpus_root, dict):
        return {k: Path(v).resolve() for k, v in corpus_root.items()}
    return {"root": Path(corpus_root).resolve()}


def _has_bwrap() -> bool:
    return shutil.which("bwrap") is not None


_BWRAP_PROBE_CACHE: tuple[bool, str] | None = None


def reset_bwrap_probe_cache() -> None:
    """Reset the cached bubblewrap usability probe (primarily for tests)."""
    global _BWRAP_PROBE_CACHE
    _BWRAP_PROBE_CACHE = None


def _bwrap_base_args() -> list[str]:
    cmd = [
        "bwrap",
        "--unshare-net",
        "--die-with-parent",
        "--ro-bind", "/usr", "/usr",
        "--ro-bind", "/lib", "/lib",
        "--ro-bind", "/bin", "/bin",
        "--tmpfs", "/tmp",
    ]
    if Path("/lib64").exists():
        cmd.extend(["--ro-bind", "/lib64", "/lib64"])
    if Path("/opt").exists():
        cmd.extend(["--ro-bind", "/opt", "/opt"])
    return cmd


def probe_bwrap(*, use_cache: bool = True) -> tuple[bool, str]:
    """Verify whether `bwrap --unshare-net` actually starts on this host.

    Some Linux containers ship `/usr/bin/bwrap` without user-namespace or
    loopback (`RTM_NEWADDR`) permissions. Probing once avoids failing every
    repro with a bwrap startup error and records the exact fallback reason.
    """
    global _BWRAP_PROBE_CACHE
    if use_cache and _BWRAP_PROBE_CACHE is not None:
        return _BWRAP_PROBE_CACHE
    if not _has_bwrap():
        res = (False, "")
        if use_cache:
            _BWRAP_PROBE_CACHE = res
        return res
    cmd = _bwrap_base_args() + ["--chdir", "/tmp", sys.executable, "-I", "-c", "pass"]
    safe_env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
    try:
        proc = subprocess.run(
            cmd, env=safe_env, capture_output=True, text=True, timeout=5
        )
        if proc.returncode == 0:
            res = (True, "")
        else:
            err = (proc.stderr or proc.stdout or "").strip().splitlines()
            msg = err[0] if err else f"exit code {proc.returncode}"
            res = (False, f"bwrap unavailable at runtime ({msg})")
    except (OSError, subprocess.TimeoutExpired) as exc:
        res = (False, f"bwrap unavailable at runtime ({exc})")
    if use_cache:
        _BWRAP_PROBE_CACHE = res
    return res


def _is_bwrap_startup_failure(proc: subprocess.CompletedProcess) -> bool:
    if proc.returncode == 0:
        return False
    stderr = (proc.stderr or "").strip()
    stdout = (proc.stdout or "").strip()
    return (not stdout) and ("bwrap:" in stderr)


def run_repro_script(
    script: str,
    corpus_root: Path | dict[str, Path],
    *,
    allowed_local_roots: set[str] | None = None,
    extra_sys_path: list[Path] | None = None,
    cpu_limit_s: int = DEFAULT_CPU_LIMIT_S,
    wall_timeout_s: int = DEFAULT_WALL_TIMEOUT_S,
    mem_limit_bytes: int = DEFAULT_MEM_LIMIT_BYTES,
    fsize_limit_bytes: int = DEFAULT_FSIZE_LIMIT_BYTES,
    prefer_bwrap: bool = True,
) -> dict:
    """Validate and execute a single Python repro script in an isolated sandbox."""
    ok, gate_reasons = validate_repro_script(
        script, allowed_local_roots=allowed_local_roots
    )
    if not ok:
        return {
            "status": "not-runnable",
            "isolation_mode": "static-gate",
            "bwrap_fallback_reason": None,
            "reason": "; ".join(gate_reasons),
            "script": script,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "elapsed_s": 0.0,
        }

    root_map = _resolve_corpus_map(corpus_root)
    bwrap_fallback_reason: str | None = None
    if prefer_bwrap:
        use_bwrap, probe_err = probe_bwrap()
        if not use_bwrap and probe_err:
            bwrap_fallback_reason = probe_err
    else:
        use_bwrap = False
    t0 = time.monotonic()

    with tempfile.TemporaryDirectory(prefix="ca_repro_") as tmp:
        tmp_path = Path(tmp)
        script_file = tmp_path / "repro_case.py"
        bootstrap_file = tmp_path / "sandbox_run.py"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        script_file.write_text(script, encoding="utf-8")

        # Minimal stripped environment: zero API keys or host credentials.
        safe_env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(work_dir),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "LC_ALL": "C.UTF-8",
        }

        def _exec_restricted() -> subprocess.CompletedProcess:
            host_corpus_map = {k: str(v) for k, v in root_map.items()}
            host_sys_path = [str(Path(p).resolve()) for p in (extra_sys_path or [])]
            boot = _sandbox_bootstrap(
                str(script_file),
                host_corpus_map,
                host_sys_path,
                cpu_limit_s,
                mem_limit_bytes,
                fsize_limit_bytes,
            )
            bootstrap_file.write_text(boot, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-I", str(bootstrap_file)],
                cwd=str(work_dir),
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=wall_timeout_s,
            )

        def _exec_bwrap() -> subprocess.CompletedProcess:
            bwrap_corpus_map = {k: f"/corpus/{k}" for k in root_map}
            bwrap_sys_path: list[str] = []
            extra_ro_binds: list[str] = []
            for idx, p in enumerate(extra_sys_path or []):
                rp = Path(p).resolve()
                mount = f"/ro_py/{idx}"
                extra_ro_binds.extend(["--ro-bind", str(rp), mount])
                bwrap_sys_path.append(mount)
            boot = _sandbox_bootstrap(
                "/repro/repro_case.py",
                bwrap_corpus_map,
                bwrap_sys_path,
                cpu_limit_s,
                mem_limit_bytes,
                fsize_limit_bytes,
            )
            bootstrap_file.write_text(boot, encoding="utf-8")
            cmd = _bwrap_base_args() + ["--ro-bind", str(tmp_path), "/repro"]
            for label, rpath in root_map.items():
                cmd.extend(["--ro-bind", str(rpath), f"/corpus/{label}"])
            cmd.extend(extra_ro_binds)
            cmd.extend([
                "--chdir", "/tmp",
                sys.executable, "-I", "/repro/sandbox_run.py",
            ])
            return subprocess.run(
                cmd,
                cwd=str(work_dir),
                env=safe_env,
                capture_output=True,
                text=True,
                timeout=wall_timeout_s,
            )

        isolation_mode = "bubblewrap" if use_bwrap else "restricted-subprocess"
        try:
            if use_bwrap:
                proc = _exec_bwrap()
                if _is_bwrap_startup_failure(proc):
                    err_lines = (proc.stderr or "").strip().splitlines()
                    bwrap_fallback_reason = (
                        f"bwrap failed at startup ({err_lines[0] if err_lines else proc.returncode})"
                    )
                    isolation_mode = "restricted-subprocess"
                    proc = _exec_restricted()
            else:
                proc = _exec_restricted()

            elapsed = round(time.monotonic() - t0, 4)
            stdout = (proc.stdout or "")[:8000]
            stderr = (proc.stderr or "")[:8000]
            confirmed = (
                proc.returncode == 0
                and any(line.startswith("REPRO_CONFIRMED:") for line in stdout.splitlines())
            )
            return {
                "status": "repro-confirmed" if confirmed else "repro-failed",
                "isolation_mode": isolation_mode,
                "bwrap_fallback_reason": bwrap_fallback_reason,
                "reason": (
                    "confirmed by sandboxed execution"
                    if confirmed
                    else (
                        f"exit code {proc.returncode}"
                        if proc.returncode != 0
                        else "exited 0 without REPRO_CONFIRMED output"
                    )
                ),
                "script": script,
                "exit_code": proc.returncode,
                "stdout": stdout.strip(),
                "stderr": stderr.strip(),
                "elapsed_s": elapsed,
            }
        except subprocess.TimeoutExpired as exc:
            elapsed = round(time.monotonic() - t0, 4)
            return {
                "status": "repro-failed",
                "isolation_mode": isolation_mode,
                "bwrap_fallback_reason": bwrap_fallback_reason,
                "reason": f"wall-time limit exceeded ({wall_timeout_s}s)",
                "script": script,
                "exit_code": None,
                "stdout": (exc.stdout or "")[:4000] if isinstance(exc.stdout, str) else "",
                "stderr": (exc.stderr or "")[:4000] if isinstance(exc.stderr, str) else "",
                "elapsed_s": elapsed,
            }


def _find_python_and_doc_citations(finding: dict) -> tuple[list[dict], list[dict]]:
    py_cites: list[dict] = []
    doc_cites: list[dict] = []
    for c in finding.get("citations") or []:
        p = _norm_path(c.get("path", ""))
        if p.endswith(".py"):
            py_cites.append(c)
        else:
            doc_cites.append(c)
    return py_cites, doc_cites


def synthesize_auto_repro(
    finding: dict,
    corpus_root: Path | dict[str, Path],
) -> tuple[str | None, str]:
    """Synthesize a deterministic stdlib-only Python AST/value repro script
    for verified code findings when no explicit `repro_code` was supplied.

    Supports three general Python patterns without third-party imports:
    1. Cross-repo/doc missing symbol import: doc cites `from <pkg> import <Sym>`
       and a second file cites removal/deprecation; checks the live Python
       package tree (`ast`) for `<Sym>` export/definition.
    2. Numeric constant vs doc mismatch: Python cited line assigns a numeric
       constant (or keyword/default value) that differs from a number quoted
       on the contradicting doc line (e.g., `DEFAULT_PORT = 6899` vs `6900`,
       `interval or 2.0` vs `minute`, `1_000_000` vs `600000`).
    3. Tuple/list argument-order or AST-value mismatch in a Python function:
       extracts the live Python AST node at the cited line and contrasts its
       structure against the contradicting doc quote.

    Returns (script, reason_if_none).
    """
    explicit = finding.get("repro_code")
    if isinstance(explicit, str) and explicit.strip():
        return explicit, ""

    cites = finding.get("citations") or []
    py_cites, doc_cites = _find_python_and_doc_citations(finding)

    # Pattern 1: doc `from <pkg.mod> import <Symbol>` where symbol is absent
    # from the live Python package in corpus_root (works even when both cites
    # are docs/CHANGES across paired repos, e.g., Flask docs vs Werkzeug CHANGES).
    for c in cites:
        m = re.search(
            r"\bfrom\s+([A-Za-z_][A-Za-z0-9_.]*)\s+import\s+([A-Za-z_][A-Za-z0-9_]*)",
            str(c.get("quote") or ""),
        )
        if m:
            mod_name, sym_name = m.group(1), m.group(2)
            top_pkg = mod_name.split(".")[0]
            sub_parts = mod_name.split(".")[1:]
            doc_path = _norm_path(c.get("path", ""))
            doc_line = int(c.get("line", 1))
            script = textwrap.dedent(f"""\
                import ast, json, os
                from pathlib import Path

                roots = {{k: Path(v) for k, v in json.loads(os.environ["CORPUS_ROOTS_JSON"]).items()}}
                mod_name = {mod_name!r}
                top_pkg = {top_pkg!r}
                sub_parts = {sub_parts!r}
                sym = {sym_name!r}
                doc_path = {doc_path!r}
                doc_line = {doc_line!r}

                def resolve_doc(rel):
                    if "root" in roots and (roots["root"] / rel).exists():
                        return roots["root"] / rel
                    parts = rel.split("/", 1)
                    if len(parts) == 2 and parts[0] in roots:
                        return roots[parts[0]] / parts[1]
                    raise FileNotFoundError(rel)

                doc_text = resolve_doc(doc_path).read_text(encoding="utf-8").splitlines()[doc_line - 1]
                assert sym in doc_text, f"symbol {{sym}} missing from cited doc line"

                # Locate the target package directory inside the read-only corpus.
                pkg_dirs = []
                for r in roots.values():
                    for cand in [r / "src" / top_pkg, r / top_pkg]:
                        if cand.is_dir():
                            pkg_dirs.append(cand)
                assert pkg_dirs, f"package {{top_pkg}} not found in corpus roots"

                target_files = []
                for pd in pkg_dirs:
                    sub = pd.joinpath(*sub_parts) if sub_parts else pd
                    if sub.is_dir():
                        target_files.extend(sorted(sub.rglob("*.py")))
                    elif sub.with_suffix(".py").is_file():
                        target_files.append(sub.with_suffix(".py"))
                assert target_files, f"module {{top_pkg}}.{{'.'.join(sub_parts)}} not found"

                defined_or_exported = []
                for tf in target_files:
                    tree = ast.parse(tf.read_text(encoding="utf-8"), filename=str(tf))
                    for node in ast.walk(tree):
                        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == sym:
                            defined_or_exported.append(f"{{tf.name}}:def:{{node.lineno}}")
                        elif isinstance(node, ast.Assign):
                            for tgt in node.targets:
                                if isinstance(tgt, ast.Name) and tgt.id == sym:
                                    defined_or_exported.append(f"{{tf.name}}:assign:{{node.lineno}}")
                        elif isinstance(node, ast.ImportFrom):
                            for al in node.names:
                                if (al.asname or al.name) == sym:
                                    defined_or_exported.append(f"{{tf.name}}:reexport:{{node.lineno}}")

                # Attempt live stdlib-safe import if package root has no missing deps.
                import_err = None
                try:
                    import importlib, sys
                    for pd in pkg_dirs:
                        parent = str(pd.parent)
                        if parent not in sys.path:
                            sys.path.insert(0, parent)
                    mod = importlib.import_module({mod_name!r})
                    if hasattr(mod, sym):
                        defined_or_exported.append("live_import:present")
                    else:
                        import_err = f"ImportError: cannot import name '{{sym}}' from '{{mod.__name__}}'"
                except ImportError as exc:
                    import_err = f"ImportError: {{exc}}"
                except Exception as exc:
                    import_err = f"{{type(exc).__name__}}: {{exc}}"

                assert not defined_or_exported, f"unexpectedly found {{sym}}: {{defined_or_exported}}"
                print(f"DOC_IMPORT: {{doc_path}}:{{doc_line}} -> {{doc_text.strip()}}")
                print(f"SCANNED_FILES: {{len(target_files)}} in {{mod_name!r}}; definitions=0")
                if import_err:
                    print(f"LIVE_IMPORT_CHECK: {{import_err}}")
                print(f"REPRO_CONFIRMED: {{sym}} imported in {{doc_path}}:{{doc_line}} is absent from {{mod_name}}")
            """)
            return script, ""

    if not py_cites:
        return None, "no Python source file cited (prose/document-only finding)"

    # Pattern 2: Python source line carries a numeric literal/constant assignment
    # or default value that conflicts with a different numeric literal in the
    # contradicting citation.
    py_c = py_cites[0]
    all_other_cites = doc_cites if doc_cites else py_cites[1:]
    if not all_other_cites:
        return None, "needs a second citation to contrast against Python source"
    other_c = all_other_cites[0]

    py_path = _norm_path(py_c.get("path", ""))
    py_line = int(py_c.get("line", 1))
    other_path = _norm_path(other_c.get("path", ""))
    other_line = int(other_c.get("line", 1))
    other_specs = [
        (_norm_path(c.get("path", "")), int(c.get("line", 1)))
        for c in all_other_cites
    ]
    py_quote = str(py_c.get("quote") or "")
    other_quote = str(other_c.get("quote") or "")

    script = textwrap.dedent(f"""\
        import ast, json, os, re
        from pathlib import Path

        roots = {{k: Path(v) for k, v in json.loads(os.environ["CORPUS_ROOTS_JSON"]).items()}}
        py_path = {py_path!r}
        py_line = {py_line!r}
        other_path = {other_path!r}
        other_line = {other_line!r}
        other_specs = {other_specs!r}
        py_quote = {py_quote!r}
        other_quote = {other_quote!r}

        def resolve_file(rel):
            if "root" in roots and (roots["root"] / rel).exists():
                return roots["root"] / rel
            parts = rel.split("/", 1)
            if len(parts) == 2 and parts[0] in roots:
                return roots[parts[0]] / parts[1]
            raise FileNotFoundError(rel)

        py_src = resolve_file(py_path).read_text(encoding="utf-8")
        py_lines = py_src.splitlines()
        code_line = py_lines[py_line - 1]
        doc_line_parts = []
        for op, ol in other_specs:
            ol_lines = resolve_file(op).read_text(encoding="utf-8").splitlines()
            if 1 <= ol <= len(ol_lines):
                doc_line_parts.append(ol_lines[ol - 1])
        doc_line = " ".join(doc_line_parts)

        tree = ast.parse(py_src, filename=py_path)

        # Collect AST nodes covering py_line (prefer smallest-span nodes).
        line_nodes = [
            n for n in ast.walk(tree)
            if getattr(n, "lineno", None) is not None
            and n.lineno <= py_line <= (getattr(n, "end_lineno", None) or n.lineno)
        ]
        exact_nodes = [n for n in line_nodes if getattr(n, "lineno", None) == py_line]
        assert line_nodes, f"no Python AST node covering {{py_path}}:{{py_line}}"

        # Extract numeric literals from executable Python AST nodes starting on py_line.
        py_nums = []
        for n in exact_nodes:
            for sub in ast.walk(n):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, (int, float)) and not isinstance(sub.value, bool):
                    py_nums.append(float(sub.value))
        py_nums = list(dict.fromkeys(py_nums))

        # Extract version/numeric tokens from string literals on py_line (e.g. python_requires=">=3.10" or warnings.warn("... 4.0")).
        py_str_nums = []
        if not py_nums:
            has_str_node = any(isinstance(n, ast.Constant) and isinstance(n.value, str) for n in line_nodes)
            if has_str_node and not any(isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str) for n in line_nodes):
                for tok in re.findall(r"(?<![A-Za-z0-9_])\\d+(?:\\.\\d+)+(?![A-Za-z0-9_])", code_line):
                    py_str_nums.append(tok)
        py_str_nums = list(dict.fromkeys(py_str_nums))

        # Extract numeric literals and version strings from the contradicting citation line(s).
        doc_nums = []
        doc_ver_strs = re.findall(r"(?<![A-Za-z0-9_])\\d+(?:\\.\\d+)+(?![A-Za-z0-9_])", doc_line)
        for tok in re.findall(r"(?<![A-Za-z0-9_])\\d[\\d_,]*(?:\\.\\d+)?(?![A-Za-z0-9_])", doc_line):
            cleaned = tok.replace(",", "").replace("_", "")
            try:
                doc_nums.append(float(cleaned))
            except ValueError:
                pass
        # Recognize plain time-unit phrases ("every minute" -> 60.0s, "2 minutes" -> 120.0s)
        # when code assigns an interval/timeout in seconds, avoiding raw unit confusion.
        if py_nums and any(k in code_line.lower() for k in ("interval", "timeout", "second", "delay")):
            dlow = doc_line.lower()
            sec_vals = []
            if "every minute" in dlow or "per minute" in dlow:
                sec_vals.append(60.0)
            if "every hour" in dlow or "per hour" in dlow:
                sec_vals.append(3600.0)
            for m_min in re.finditer(r"\\b(\\d+(?:\\.\\d+)?)\\s*minutes?\\b", dlow):
                sec_vals.append(float(m_min.group(1)) * 60.0)
            for m_hr in re.finditer(r"\\b(\\d+(?:\\.\\d+)?)\\s*hours?\\b", dlow):
                sec_vals.append(float(m_hr.group(1)) * 3600.0)
            if sec_vals:
                doc_nums = sec_vals
        doc_nums = list(dict.fromkeys(doc_nums))
        doc_ver_strs = list(dict.fromkeys(doc_ver_strs))

        # Case A: Numeric value mismatch between executable Python AST and cited doc line.
        # Note: if code checks `minor >= N` against a `major.minor` pin (e.g. minor >= 26 vs >=1.26),
        # treat matching minor component as aligned rather than conflicting.
        minor_aligned = (
            "minor" in code_line.lower()
            and any(
                "." in vs and vs.split(".", 1)[1].isdigit() and float(vs.split(".", 1)[1]) in set(py_nums)
                for vs in doc_ver_strs
            )
        )
        if py_nums and doc_nums and not (set(py_nums) & set(doc_nums)) and not minor_aligned:
            print(f"CODE_AST: {{py_path}}:{{py_line}} -> {{code_line.strip()}} (values={{py_nums}})")
            print(f"DOC_LINE: {{other_path}}:{{other_line}} -> {{doc_line.strip()}} (values={{doc_nums}})")
            print(f"REPRO_CONFIRMED: Python AST numeric values {{py_nums}} at {{py_path}}:{{py_line}} conflict with {{doc_nums}} at {{other_path}}:{{other_line}}")
            raise SystemExit(0)

        # Case B: Ordered sequence (list/tuple) element order reversal.
        seq_nodes = [n for n in exact_nodes if isinstance(n, (ast.List, ast.Tuple)) and len(n.elts) == 2]
        if seq_nodes:
            elts = [ast.unparse(e) for e in seq_nodes[0].elts]
            doc_tup = re.search(r"\\(\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*,\\s*([A-Za-z_][A-Za-z0-9_]*)\\s*\\)", doc_line)
            if doc_tup:
                d0, d1 = doc_tup.group(1).lower(), doc_tup.group(2).lower()
                e0, e1 = elts[0].lower(), elts[1].lower()
                if (d0 in e1 and d0 not in e0) or (d1 in e0 and d1 not in e1):
                    print(f"CODE_AST_SEQ: {{py_path}}:{{py_line}} -> {{elts}}")
                    print(f"DOC_TUPLE: {{other_path}}:{{other_line}} -> ({{d0}}, {{d1}})")
                    print(f"REPRO_CONFIRMED: Python AST order {{elts}} reverses documented order ({{d0}}, {{d1}})")
                    raise SystemExit(0)

        # Case C: Numeric docstring-vs-module-constant check inside the same Python file.
        if not py_nums and doc_nums:
            mod_assigns = []
            for n in tree.body:
                if isinstance(n, ast.Assign):
                    for tgt in n.targets:
                        if isinstance(tgt, ast.Name) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, (int, float)):
                            mod_assigns.append((tgt.id, float(n.value.value), n.lineno))
            py_line_nums = [float(t.replace(",", "").replace("_", "")) for t in re.findall(r"(?<![A-Za-z0-9_])\\d[\\d_,]*(?:\\.\\d+)?(?![A-Za-z0-9_])", code_line)]
            matching_const = [a for a in mod_assigns if a[1] in doc_nums and a[1] not in py_line_nums]
            if matching_const and py_line_nums:
                name, val, ln = matching_const[0]
                print(f"MODULE_CONST: {{py_path}}:{{ln}} {{name}} = {{val}}")
                print(f"STALE_DOCSTRING: {{py_path}}:{{py_line}} -> {{code_line.strip()}} (values={{py_line_nums}})")
                print(f"CONTRADICTING_CITE: {{other_path}}:{{other_line}} -> {{doc_line.strip()}}")
                print(f"REPRO_CONFIRMED: live constant {{name}}={{val}} (line {{ln}}) conflicts with docstring value {{py_line_nums}} (line {{py_line}})")
                raise SystemExit(0)

        # Case D: Version/specifier string literal in executable Python call/kwarg vs doc version.
        if py_str_nums and doc_ver_strs and not (set(py_str_nums) & set(doc_ver_strs)):
            print(f"CODE_VER_LITERAL: {{py_path}}:{{py_line}} -> {{code_line.strip()}} (versions={{py_str_nums}})")
            print(f"DOC_VER_LINE: {{other_path}}:{{other_line}} -> {{doc_line.strip()}} (versions={{doc_ver_strs}})")
            print(f"REPRO_CONFIRMED: Python literal version {{py_str_nums}} at {{py_path}}:{{py_line}} conflicts with {{doc_ver_strs}} at {{other_path}}:{{other_line}}")
            raise SystemExit(0)

        # Helper: locate module import path for py_path inside read-only corpus roots.
        def _import_target_module():
            import importlib, sys
            p_norm = py_path.replace("\\\\", "/")
            # Strip repo prefix if multi-root
            rel_parts = p_norm.split("/")
            pkg_parent = None
            mod_dotted = None
            for r in roots.values():
                for candidate_rel in (p_norm, "/".join(rel_parts[1:]) if len(rel_parts) > 1 else ""):
                    if not candidate_rel:
                        continue
                    full = r / candidate_rel
                    if full.is_file():
                        if candidate_rel.startswith("src/"):
                            pkg_parent = r / "src"
                            mod_dotted = candidate_rel[4:-3].replace("/", ".")
                        else:
                            pkg_parent = r
                            mod_dotted = candidate_rel[:-3].replace("/", ".")
                        break
                if mod_dotted:
                    break
            if not (pkg_parent and mod_dotted):
                return None, None
            if str(pkg_parent) not in sys.path:
                sys.path.insert(0, str(pkg_parent))
            # Also expose sibling src/ roots in multi-root stacks (e.g. flask + werkzeug)
            for r in roots.values():
                for cand in (r / "src", r):
                    if cand.is_dir() and str(cand) not in sys.path:
                        sys.path.insert(0, str(cand))
            try:
                return importlib.import_module(mod_dotted), mod_dotted
            except Exception:
                return None, mod_dotted

        # Find enclosing class & function covering py_line.
        enclosing_cls = None
        enclosing_fn = None
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef) and n.lineno <= py_line <= (getattr(n, "end_lineno", None) or n.lineno):
                enclosing_cls = n
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno <= py_line <= (getattr(n, "end_lineno", None) or n.lineno):
                enclosing_fn = n

        # Case E: Live behavioral method call when doc claims method accepts None/iterable.
        if (
            enclosing_cls is not None
            and enclosing_fn is not None
            and enclosing_fn.lineno == py_line
            and ("none" in doc_line.lower() or "iterable" in doc_line.lower())
        ):
            mod, mod_name = _import_target_module()
            if mod is not None and hasattr(mod, enclosing_cls.name):
                cls_obj = getattr(mod, enclosing_cls.name)
                try:
                    inst = cls_obj()
                    meth = getattr(inst, enclosing_fn.name)
                    errs = []
                    for label, arg in (("None", None), ("iter([b'a'])", iter([b"a"]))):
                        try:
                            meth(arg)
                        except TypeError as exc:
                            errs.append(f"{{label}} -> TypeError: {{exc}}")
                    if errs:
                        print(f"LIVE_MODULE: {{mod_name}}.{{enclosing_cls.name}}.{{enclosing_fn.name}}")
                        for em in errs:
                            print(f"LIVE_CALL: {{em}}")
                        print(f"REPRO_CONFIRMED: live {{enclosing_cls.name}}().{{enclosing_fn.name}} rejected documented input ({{'; '.join(errs)}})")
                        raise SystemExit(0)
                except Exception:
                    pass

        # Case F: Live default-attribute boolean guard (e.g., conditional=bool(self.cache) with cache=None).
        m_bool = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\\s*=\\s*bool\\(\\s*self\\.([A-Za-z_][A-Za-z0-9_]*)\\s*\\)", code_line)
        if m_bool and enclosing_cls is not None:
            kw_name, attr_name = m_bool.group(1), m_bool.group(2)
            init_fn = next((n for n in enclosing_cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"), None)
            default_val = "__MISSING__"
            if init_fn is not None:
                args = init_fn.args.args
                defs = init_fn.args.defaults
                for arg, dnode in zip(args[len(args) - len(defs):], defs):
                    if arg.arg == attr_name and isinstance(dnode, ast.Constant):
                        default_val = dnode.value
            if default_val in (None, False, 0, ""):
                live_note = ""
                mod, mod_name = _import_target_module()
                if mod is not None and hasattr(mod, enclosing_cls.name):
                    try:
                        inst = getattr(mod, enclosing_cls.name)(lambda e, s: [], {{}})
                        live_val = getattr(inst, attr_name, "__NA__")
                        live_note = f"; live instance self.{{attr_name}}={{live_val!r}} -> bool={{bool(live_val)}}"
                    except Exception:
                        pass
                print(f"CLASS_INIT_DEFAULT: {{enclosing_cls.name}}.__init__ {{attr_name}}={{default_val!r}}")
                print(f"CALL_SITE: {{py_path}}:{{py_line}} -> {{code_line.strip()}}")
                print(f"REPRO_CONFIRMED: {{enclosing_cls.name}} passes {{kw_name}}=bool(self.{{attr_name}}) which evaluates to False by default{{live_note}}")
                raise SystemExit(0)

        # Case G: Missing documented class attribute (e.g. :attr:`.Request.max_form_memory_parts`).
        m_attr = re.search(r"([A-Z][A-Za-z0-9_]*)\\.([a-z_][a-z0-9_]*)", doc_line)
        if m_attr and enclosing_cls is not None and enclosing_cls.name == m_attr.group(1):
            doc_attr = m_attr.group(2)
            defined_attrs = set()
            for n in enclosing_cls.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    defined_attrs.add(n.name)
                elif isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Name):
                            defined_attrs.add(t.id)
                elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                    defined_attrs.add(n.target.id)
            if doc_attr not in defined_attrs:
                # Also verify not present on any base class in corpus roots
                found_elsewhere = []
                for r in roots.values():
                    for p in r.rglob("*.py"):
                        try:
                            if doc_attr in p.read_text(encoding="utf-8", errors="ignore"):
                                found_elsewhere.append(p.name)
                        except OSError:
                            pass
                if not found_elsewhere:
                    print(f"DOC_ATTR: {{other_path}}:{{other_line}} -> {{enclosing_cls.name}}.{{doc_attr}}")
                    print(f"CODE_CLASS: {{py_path}} class {{enclosing_cls.name}} defines {{sorted(a for a in defined_attrs if 'form' in a or (enclosing_fn and a == enclosing_fn.name))}}")
                    print(f"REPRO_CONFIRMED: documented attribute {{enclosing_cls.name}}.{{doc_attr}} does not exist anywhere in the Python source")
                    raise SystemExit(0)

        # Case H: Live duplicate URL routing exception (raise DuplicateRuleError vs /static shadowing doc).
        if "DuplicateRuleError" in code_line:
            mod, mod_name = _import_target_module()
            if mod_name and "." in mod_name:
                parent_mod_name = mod_name.rsplit(".", 1)[0]
                try:
                    import importlib
                    rmod = importlib.import_module(parent_mod_name)
                    if hasattr(rmod, "Map") and hasattr(rmod, "Rule"):
                        m = rmod.Map([rmod.Rule("/static/<path:filename>", endpoint="static")])
                        try:
                            m.add(rmod.Rule("/static/<path:filename>", endpoint="bp.static"))
                        except Exception as exc:
                            if type(exc).__name__ == "DuplicateRuleError":
                                print(f"LIVE_ROUTING: {{parent_mod_name}}.Map.add duplicate /static/<path:filename>")
                                print(f"LIVE_EXCEPTION: {{type(exc).__name__}}: {{exc}}")
                                print(f"REPRO_CONFIRMED: live Map.add raised {{type(exc).__name__}} instead of shadowing /static")
                                raise SystemExit(0)
                except Exception:
                    pass

        # Case I: String constant/template mismatch (e.g. .dq2 vs .dq) or live HTTP status phrase mismatch.
        for n in exact_nodes:
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                sval = n.value.value
                m_suf = re.search(r"(\\.[A-Za-z0-9_]+)$", sval)
                if m_suf and m_suf.group(1) not in doc_line:
                    doc_sufs = re.findall(r"\\.[A-Za-z0-9_]+", doc_line)
                    if doc_sufs and any(sval.endswith(ds) is False and ds != m_suf.group(1) for ds in doc_sufs):
                        rendered = sval.format(hostname="w1@example.com") if "{{hostname}}" in sval else sval
                        print(f"CODE_TEMPLATE: {{py_path}}:{{py_line}} -> {{sval!r}} (renders {{rendered!r}})")
                        print(f"DOC_EXAMPLE: {{other_path}}:{{other_line}} -> {{doc_line.strip()}}")
                        print(f"REPRO_CONFIRMED: Python format {{sval!r}} produces {{rendered!r}}, conflicting with doc {{doc_line.strip()!r}}")
                        raise SystemExit(0)
        m_status_doc = re.search(r'''['"](4\\d\\d|5\\d\\d|2\\d\\d)\\s+([A-Z ]{{3,}})['"]''', doc_line)
        m_status_py = re.search(r'''['"](4\\d\\d|5\\d\\d|2\\d\\d)\\s+([A-Z][a-zA-Z ]{{2,}})['"]''', code_line)
        if m_status_doc and m_status_py and m_status_doc.group(1) == m_status_py.group(1) and m_status_doc.group(2) != m_status_py.group(2):
            live_status = None
            try:
                import importlib, sys
                for r in roots.values():
                    if (r / "src").is_dir() and str(r / "src") not in sys.path:
                        sys.path.insert(0, str(r / "src"))
                wmod = importlib.import_module("werkzeug.wrappers")
                live_status = wmod.Response("x", status=int(m_status_doc.group(1))).status
            except Exception:
                pass
            print(f"DOC_STATUS: {{other_path}}:{{other_line}} -> {{m_status_doc.group(0)}}")
            print(f"CODE_OR_LIVE_STATUS: {{live_status or m_status_py.group(0)!r}}")
            print(f"REPRO_CONFIRMED: live/tested status {{live_status or m_status_py.group(0)!r}} differs in casing from doc {{m_status_doc.group(0)}}")
            raise SystemExit(0)

        # Case J: Live WSGI middleware environ-key mutation check (e.g. ProxyFix SERVER_NAME/SERVER_PORT).
        if enclosing_cls is not None and any(
            isinstance(n, ast.FunctionDef) and n.name == "__call__" and len(n.args.args) >= 3
            for n in enclosing_cls.body
        ):
            env_keys = sorted(set(re.findall(r"\\b(SERVER_NAME|SERVER_PORT|SCRIPT_NAME|REMOTE_ADDR)\\b", code_line)))
            if env_keys and ("does not modify" in doc_line.lower() or "no longer" in doc_line.lower()):
                mod, mod_name = _import_target_module()
                if mod is not None and hasattr(mod, enclosing_cls.name):
                    try:
                        cls_obj = getattr(mod, enclosing_cls.name)
                        seen_env = {{}}
                        def _dummy_app(env, start_response):
                            seen_env.update(env)
                            return [b"ok"]
                        mw = cls_obj(_dummy_app, x_host=1, x_for=1, x_proto=1, x_port=1, x_prefix=1)
                        orig_env = {{
                            "REQUEST_METHOD": "GET",
                            "PATH_INFO": "/",
                            "SERVER_NAME": "orig.local",
                            "SERVER_PORT": "80",
                            "SCRIPT_NAME": "",
                            "REMOTE_ADDR": "127.0.0.1",
                            "wsgi.url_scheme": "http",
                            "HTTP_X_FORWARDED_HOST": "forwarded.example:8443",
                        }}
                        mw(dict(orig_env), lambda s, h: None)
                        unchanged = [k for k in env_keys if seen_env.get(k) == orig_env.get(k)]
                        if unchanged:
                            print(f"LIVE_WSGI: {{mod_name}}.{{enclosing_cls.name}} with HTTP_X_FORWARDED_HOST='forwarded.example:8443'")
                            print(f"LIVE_ENVIRON_UNCHANGED: {{{{k: seen_env.get(k) for k in unchanged}}}}")
                            print(f"STALE_DOCSTRING: {{py_path}}:{{py_line}} -> {{code_line.strip()}}")
                            print(f"REPRO_CONFIRMED: live {{enclosing_cls.name}} left {{unchanged}} unmodified despite docstring at {{py_path}}:{{py_line}}")
                            raise SystemExit(0)
                    except Exception:
                        pass

        # Case K: Executable Python string-tuple membership drift (e.g. endswith((".html", ..., ".svg")) vs doc list).
        for n in exact_nodes:
            for sub in ast.walk(n):
                if isinstance(sub, (ast.Tuple, ast.List, ast.Set)) and len(sub.elts) >= 3:
                    if all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in sub.elts):
                        vals = [e.value for e in sub.elts]
                        present = [v for v in vals if v in doc_line]
                        missing = [v for v in vals if v not in doc_line]
                        # Check first cited doc line + its immediate continuation line (wrapped prose lists)
                        op0, ol0 = other_specs[0]
                        ol0_all = resolve_file(op0).read_text(encoding="utf-8").splitlines()
                        first_window = " ".join(ol0_all[max(0, ol0 - 1):min(len(ol0_all), ol0 + 1)])
                        present_first = [v for v in vals if v in first_window]
                        missing_first = [v for v in vals if v not in first_window]
                        if len(present_first) >= 2 and missing_first:
                            print(f"CODE_TUPLE: {{py_path}}:{{py_line}} -> {{vals}}")
                            print(f"DOC_OMITS: {{op0}}:{{ol0}} lists {{present_first}} but omits {{missing_first}}")
                            print(f"REPRO_CONFIRMED: Python tuple {{vals}} at {{py_path}}:{{py_line}} includes {{missing_first}} absent from {{op0}}:{{ol0}}")
                            raise SystemExit(0)

        # Case L: Exception-class mismatch (e.g. code raises OSError while doc promises SSLError).
        m_raise = re.search(r"\\braise\\s+([A-Z][A-Za-z0-9_]*Error|[A-Z][A-Za-z0-9_]*Exception)\\b", code_line)
        if m_raise:
            raised_exc = m_raise.group(1)
            doc_excs = sorted(set(re.findall(r"\\b([A-Z][A-Za-z0-9_]*Error|[A-Z][A-Za-z0-9_]*Exception)\\b", doc_line)))
            other_excs = [e for e in doc_excs if e != raised_exc]
            if other_excs:
                import builtins
                cls_raised = getattr(builtins, raised_exc, None)
                cls_doc = getattr(builtins, other_excs[0], None)
                # Built-in base exception (e.g. OSError) cannot be a subclass of a narrower
                # library/stdlib subclass (e.g. SSLError) or a distinct built-in exception.
                not_sub = True
                if isinstance(cls_raised, type) and isinstance(cls_doc, type):
                    not_sub = not issubclass(cls_raised, cls_doc)
                if not_sub:
                    print(f"CODE_RAISES: {{py_path}}:{{py_line}} -> {{code_line.strip()}} ({{raised_exc}})")
                    print(f"DOC_PROMISES: {{other_path}}:{{other_line}} -> {{doc_line.strip()}} ({{other_excs[0]}})")
                    print(f"SUBCLASS_CHECK: issubclass({{raised_exc}}, {{other_excs[0]}}) == False")
                    print(f"REPRO_CONFIRMED: {{py_path}}:{{py_line}} raises {{raised_exc}}, which is not a subclass of documented {{other_excs[0]}}")
                    raise SystemExit(0)

        # Case M: Public top-level function count mismatch (e.g. doc says '7 methods' while api.py defines 8).
        m_cnt = re.search(r"\\b(\\d+)\\s+(?:main\\s+|public\\s+)?(?:methods|functions)\\b", doc_line.lower())
        if m_cnt and enclosing_fn is not None and enclosing_cls is None:
            doc_n = int(m_cnt.group(1))
            pub_fns = [
                n.name for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_")
            ]
            if pub_fns and len(pub_fns) != doc_n:
                print(f"CODE_PUBLIC_FUNCS: {{py_path}} defines {{len(pub_fns)}} -> {{pub_fns}}")
                print(f"DOC_COUNT: {{other_path}}:{{other_line}} -> {{doc_n}}")
                print(f"REPRO_CONFIRMED: {{py_path}} defines {{len(pub_fns)}} public functions ({{pub_fns}}), conflicting with documented count {{doc_n}}")
                raise SystemExit(0)

        raise AssertionError(
            f"automatic AST repro could not isolate an unambiguous value or order conflict "
            f"(py_nums={{py_nums}}, py_str_nums={{py_str_nums}}, doc_nums={{doc_nums}})"
        )
    """)
    return script, ""


def run_repros_for_report(
    verified_report: dict,
    corpus_root: Path | dict[str, Path],
    *,
    repro_overrides: dict[int, str] | None = None,
    cpu_limit_s: int = DEFAULT_CPU_LIMIT_S,
    wall_timeout_s: int = DEFAULT_WALL_TIMEOUT_S,
    prefer_bwrap: bool = True,
) -> dict:
    """Run sandboxed repros for all verified findings in a report.

    Returns a structured evidence dict recording every finding's repro status
    (`repro-confirmed`, `repro-failed`, or `not-runnable`), isolation mode,
    script, stdout/stderr, and summary counts.
    """
    overrides = repro_overrides or {}
    verified = verified_report.get("verified") or []
    results: list[dict] = []
    counts = {"repro-confirmed": 0, "repro-failed": 0, "not-runnable": 0}

    for idx, entry in enumerate(verified):
        finding = entry.get("finding") or entry
        if idx in overrides:
            script: str | None = overrides[idx]
            no_reason = ""
            origin = "override"
        elif isinstance(finding.get("repro_code"), str) and finding["repro_code"].strip():
            script = finding["repro_code"]
            no_reason = ""
            origin = "finding_repro_code"
        else:
            script, no_reason = synthesize_auto_repro(finding, corpus_root)
            origin = "auto_ast"

        if script is None:
            res = {
                "status": "not-runnable",
                "isolation_mode": "none",
                "reason": no_reason,
                "script": None,
                "exit_code": None,
                "stdout": "",
                "stderr": "",
                "elapsed_s": 0.0,
            }
        else:
            res = run_repro_script(
                script,
                corpus_root,
                cpu_limit_s=cpu_limit_s,
                wall_timeout_s=wall_timeout_s,
                prefer_bwrap=prefer_bwrap,
            )

        counts[res["status"]] += 1
        results.append({
            "finding_index": idx,
            "claim": finding.get("claim", ""),
            "contradiction_type": finding.get("contradiction_type") or finding.get("type", ""),
            "severity": finding.get("severity", ""),
            "origin": origin,
            **res,
        })

    bwrap_usable, bwrap_err = probe_bwrap() if prefer_bwrap else (False, "")
    fallback_reasons = [
        r["bwrap_fallback_reason"] for r in results if r.get("bwrap_fallback_reason")
    ]
    effective_fallback = (
        fallback_reasons[0] if fallback_reasons else (bwrap_err or None)
    )
    used_modes = sorted({
        r["isolation_mode"] for r in results
        if r.get("isolation_mode") not in (None, "none", "static-gate")
    })
    return {
        "bwrap_available": _has_bwrap(),
        "bwrap_usable": bool(bwrap_usable and not fallback_reasons),
        "bwrap_fallback_reason": effective_fallback,
        "isolation_mode": (
            used_modes[0]
            if len(used_modes) == 1
            else ("bubblewrap" if (bwrap_usable and not fallback_reasons) else "restricted-subprocess")
        ),
        "limits": {
            "cpu_limit_s": cpu_limit_s,
            "wall_timeout_s": wall_timeout_s,
            "mem_limit_bytes": DEFAULT_MEM_LIMIT_BYTES,
            "fsize_limit_bytes": DEFAULT_FSIZE_LIMIT_BYTES,
        },
        "counts": counts,
        "results": results,
    }
