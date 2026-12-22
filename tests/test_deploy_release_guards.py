"""Release/deploy guards (2026-11-30 incident: sha-b36076c = v2.10.0 reached
production instead of v2.13.0 while every check stayed green).

- smoke_test.sh with EXPECTED_VERSION must fail when /healthz/ reports another
  release, and pass when it matches;
- the production job resolves the image's release version, warns when it is
  not the newest release on main, and passes that version to the smoke test;
- the manual-only production gates are unchanged;
- staging's report never presents a skipped deploy as a deployment;
- build.yml's fallback build has the id its digest verification reads.
"""

import json
import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml
from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[1]


def _bash_bin() -> str:
    """Resolve bash on Linux CI and on Windows dev machines (Git Bash is not always on PATH).

    On Windows ``shutil.which("bash")`` may return the WSL stub in System32, which
    fails when no distro is installed. Prefer Git for Windows before falling back
    to PATH discovery or POSIX paths.
    """
    candidates = (
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
    )
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    found = shutil.which("bash")
    if found:
        return found
    for candidate in ("/bin/bash", "/usr/bin/bash"):
        if Path(candidate).exists():
            return candidate
    return "bash"
WF = ROOT / ".github" / "workflows"
SMOKE = ROOT / "deploy" / "scripts" / "smoke_test.sh"


def _stub_server(version: str) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server API
            path = self.path.split("?")[0]
            if path == "/healthz/":
                body, status, ctype = json.dumps({"status": "ok", "db": True, "version": version}), 200, "application/json"
            elif path in ("/", "/login"):
                body, status, ctype = "<!doctype html><div id=root></div>", 200, "text/html"
            elif path == "/api/auth/me/":
                body, status, ctype = "{}", 401, "application/json"
            else:
                body, status, ctype = "not found", 404, "text/plain"
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _run_smoke(served: str, expected: str | None) -> subprocess.CompletedProcess:
    server = _stub_server(served)
    try:
        # Keep the OS environment (SystemRoot etc. is needed by Git Bash on Windows)
        # but pin PATH to the helper set the smoke script expects.
        env = {**os.environ, "PATH": "/usr/bin:/bin:/usr/local/bin"}
        if expected is not None:
            env["EXPECTED_VERSION"] = expected
        return subprocess.run(
            [_bash_bin(), str(SMOKE), f"http://127.0.0.1:{server.server_address[1]}"],
            capture_output=True, text=True, env=env, timeout=120,
        )
    finally:
        server.shutdown()


class SmokeTestVersionTests(SimpleTestCase):
    def test_stale_release_fails_the_smoke_test(self):
        result = _run_smoke(served="2.10.0", expected="2.13.0")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("FAIL release version -> 2.10.0 (expected 2.13.0)", result.stdout)

    def test_expected_release_passes(self):
        result = _run_smoke(served="2.13.0", expected="2.13.0")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ok   release version -> 2.13.0", result.stdout)

    def test_without_expected_version_it_only_reports(self):
        result = _run_smoke(served="2.13.0", expected=None)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("info served release version -> 2.13.0", result.stdout)


class DeployWorkflowGuardTests(SimpleTestCase):
    def setUp(self):
        self.deploy = yaml.safe_load((WF / "deploy.yml").read_text(encoding="utf-8"))
        self.prod = self.deploy["jobs"]["production"]
        self.staging = self.deploy["jobs"]["staging"]

    def _step(self, job, *, name=None, step_id=None):
        for step in job["steps"]:
            if (name and step.get("name") == name) or (step_id and step.get("id") == step_id):
                return step
        self.fail(f"step {name or step_id} missing")

    def test_production_stays_manual_and_gated(self):
        self.assertEqual(self.prod["if"], "${{ github.event_name == 'workflow_dispatch' }}")
        self.assertEqual(self.prod["environment"], "production")
        guard = self._step(self.prod, name="Guard — confirmation and immutable tag")["run"]
        self.assertIn('"deploy grandec.uz"', guard)
        self.assertIn("^sha-[0-9a-f]{7}$", guard)

    def test_production_resolves_and_checks_release_version(self):
        ver = self._step(self.prod, step_id="ver")["run"]
        self.assertIn("--grep='^chore(release):'", ver)
        self.assertIn("::warning title=Not the newest release::", ver)
        health = self._step(self.prod, name="Production health")
        self.assertEqual(health["env"]["EXPECTED_VERSION"], "${{ steps.ver.outputs.version }}")
        names = [s.get("name") or s.get("uses") for s in self.prod["steps"]]
        self.assertLess(names.index("Resolve release version of the requested image"), names.index("Deploy to production"))

    def test_staging_report_does_not_claim_a_skipped_deploy(self):
        smoke = self._step(self.staging, name="Staging smoke tests")
        self.assertEqual(smoke["env"]["EXPECTED_VERSION"], "${{ steps.tag.outputs.version }}")
        report = self._step(self.staging, name="Release report")["run"]
        self.assertIn("**NOT deployed**", report)

    def test_build_fallback_digest_is_verified(self):
        build = yaml.safe_load((WF / "build.yml").read_text(encoding="utf-8"))
        steps = build["jobs"]["build"]["steps"]
        fallback = next(s for s in steps if s.get("name") == "Build & push (fallback without cache export)")
        self.assertEqual(fallback.get("id"), "build_fallback")
        verify = next(s for s in steps if s.get("id") == "verify")["run"]
        self.assertIn("steps.build_fallback.outputs.digest", verify)
