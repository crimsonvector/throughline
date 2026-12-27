"""The start and end signals sent to an outside watcher, received by a real local web server."""

import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

DEPLOY = Path(__file__).parents[1] / "deploy"

needs_linux = pytest.mark.skipif(sys.platform != "linux", reason="runs on the Linux server")


@pytest.fixture
def watcher():
    """A stand-in for the watching service. Refuses the first `refuse` signals."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
            server.got.append((self.path, body))
            self.send_response(503 if len(server.got) <= server.refuse else 200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.got, server.refuse = [], 0
    server.url = f"http://127.0.0.1:{server.server_port}/abc"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def signal(*args, **env):
    return subprocess.run(["/bin/bash", str(DEPLOY / "alert.sh"), *args], timeout=30,
                          capture_output=True, text=True, env={"PATH": os.environ["PATH"], **env})


@needs_linux
def test_reports_that_a_run_started(watcher):
    signal("start", ALERT_URL=watcher.url)
    assert watcher.got == [("/abc/start", "")]


@needs_linux
def test_reports_that_a_run_succeeded(watcher):
    signal("end", ALERT_URL=watcher.url, SERVICE_RESULT="success", EXIT_STATUS="0")
    assert watcher.got == [("/abc", "")]


@needs_linux
@pytest.mark.parametrize("result, status", [("exit-code", "1"), ("oom-kill", "KILL"),
                                            ("timeout", "TERM")])
def test_reports_a_failure_and_its_kind(watcher, result, status):
    signal("end", ALERT_URL=watcher.url, SERVICE_RESULT=result, EXIT_STATUS=status)
    assert watcher.got == [("/abc/fail", f"{result}, status {status}")]


@needs_linux
def test_an_unknown_result_counts_as_a_failure(watcher):
    signal("end", ALERT_URL=watcher.url)
    assert [path for path, _ in watcher.got] == ["/abc/fail"]


@needs_linux
def test_tries_again_when_the_watcher_is_briefly_unavailable(watcher):
    watcher.refuse = 1
    assert signal("end", ALERT_URL=watcher.url, SERVICE_RESULT="success").returncode == 0
    assert [path for path, _ in watcher.got] == ["/abc", "/abc"]


@needs_linux
def test_keeps_the_address_out_of_the_log_when_the_watcher_refuses(watcher):
    watcher.refuse = 99
    done = signal("end", ALERT_URL=watcher.url, SERVICE_RESULT="success")
    assert done.returncode != 0 and "503" in done.stderr
    assert "/abc" not in done.stdout + done.stderr


@needs_linux
def test_does_nothing_until_an_address_is_set(watcher):
    assert signal("start").returncode == 0
    assert signal("end", SERVICE_RESULT="exit-code", EXIT_STATUS="1").returncode == 0
    assert watcher.got == []


def test_the_service_signals_start_and_end_but_never_depends_on_it():
    lines = (DEPLOY / "throughline.service").read_text(encoding="utf-8").splitlines()
    script = "/bin/bash /opt/throughline/deploy/alert.sh"
    # The leading "-" means a failure here is ignored, as is a missing address file.
    assert f"ExecStartPre=-{script} start" in lines
    assert f"ExecStopPost=-{script} end" in lines
    assert "EnvironmentFile=-/etc/throughline/alert.env" in lines
