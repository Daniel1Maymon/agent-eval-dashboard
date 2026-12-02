"""Tests for the local server (spec 5.7 and 10.3, T87-T98).

Interface these tests pin down (the spec names no function, see 5.7):

    agent_eval_dashboard.server.serve(db_path, experiment=None, *, port=8000, open_browser=True)

- It blocks: load the runs once, bind 127.0.0.1:<port> (port 0 or a busy port -> a free port),
  open the browser with webbrowser.open(url) unless open_browser is False, print
  "Serving at http://localhost:<port>  (Ctrl+C to stop)", then serve_forever().
- The command without -o calls it; "--no-browser" maps to open_browser=False.

The tests get the live server object by wrapping socketserver.BaseServer.serve_forever, and stop it
with shutdown(). Requests use http.client. No real browser: webbrowser.open is always patched.
"""

from __future__ import annotations

import hashlib
import http.client
import queue
import re
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import NEW_SCHEMA, TOOLS, insert_run, make_db, page_data

from agent_eval_dashboard import cli

SERVING = re.compile(r"Serving at (http://localhost:(\d+))  \(Ctrl\+C to stop\)")
DEADLINE = 2.0


@pytest.fixture(autouse=True)
def no_browser(monkeypatch) -> list:
    """Every test: webbrowser.open only records its calls."""
    import webbrowser

    calls: list = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: calls.append(url) or True)
    return calls


@pytest.fixture
def live(monkeypatch) -> list:
    """Every server object that reaches serve_forever(), in order."""
    servers: list = []
    original = socketserver.BaseServer.serve_forever

    def recording(self, *args, **kwargs):
        servers.append(self)
        if not args:
            kwargs.setdefault("poll_interval", 0.02)   # quick shutdown() in tests
        return original(self, *args, **kwargs)

    monkeypatch.setattr(socketserver.BaseServer, "serve_forever", recording)
    return servers


@contextmanager
def running(target, live: list) -> Iterator:
    """Run target() in a thread until its server is serving; yield the server; then shut it down."""
    errors: list = []

    def run():
        try:
            target()
        except BaseException as e:   # SystemExit from argparse too: report it, not a timeout
            errors.append(e)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    end = time.monotonic() + DEADLINE
    while not live and thread.is_alive() and time.monotonic() < end:
        time.sleep(0.01)
    if errors:
        raise errors[0]
    assert live, "the server never reached serve_forever()"
    httpd = live[-1]
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(DEADLINE)


@contextmanager
def serving(db: Path, live: list, **kwargs) -> Iterator:
    """The server function in a thread, on a free port, with no browser."""
    from agent_eval_dashboard import server

    kwargs.setdefault("port", 0)
    kwargs.setdefault("open_browser", False)
    experiment = kwargs.pop("experiment", None)
    with running(lambda: server.serve(str(db), experiment, **kwargs), live) as httpd:
        yield httpd


def request(port: int, method: str = "GET", path: str = "/", host: str | None = "default"
            ) -> tuple[int, dict, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=DEADLINE)
    try:
        if host == "default":
            conn.request(method, path)
        else:
            conn.putrequest(method, path, skip_host=True)
            if host is not None:
                conn.putheader("Host", host)
            conn.endheaders()
        resp = conn.getresponse()
        return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
    finally:
        conn.close()


def get(port: int, path: str = "/") -> tuple[int, dict, bytes]:
    return request(port, "GET", path, host=f"localhost:{port}")


def batch_ids(body: bytes) -> list[str]:
    return [b["id"] for b in page_data(body.decode("utf-8"))["batches"]]


def add_batch(db: Path, label: str = "clear") -> None:
    from agent_eval_dashboard import AgentResult, run_eval

    run_eval(experiment="exp-a", label=label, agent=lambda i, m: AgentResult(
                 calls=[{"tool": "get_order", "args": {}}], answer="ok"),
             cases=[{"case_id": "c01", "input": "Where is 1003?", "expected_tools": ["get_order"]}],
             models=["haiku"], repeats=1, tools=TOOLS, harness="fake", db=str(db))


@pytest.fixture
def filled(db: Path) -> Path:
    """2 batches, b1 then b2, written with raw SQL (so the fixture needs no new recorder code)."""
    make_db(db, NEW_SCHEMA)
    insert_run(db, "r1", batch_id="b1", results={"c01": "PASS", "c02": "FAIL"}, saved_at="2026-12-02T10:00:00Z")
    insert_run(db, "r2", batch_id="b2", results={"c01": "PASS"}, saved_at="2026-12-02T11:00:00Z")
    return db


# ---------------------------------------------------------------- The local server


def test_t87_get_root_returns_the_page(filled: Path, live: list) -> None:
    from datetime import UTC, datetime

    from agent_eval_dashboard.report import build_page, load_runs, render_html

    with serving(filled, live) as httpd:
        assert httpd.server_address[0] == "127.0.0.1"
        status, headers, body = get(httpd.server_address[1])
    assert status == 200
    assert headers["content-type"] == "text/html; charset=utf-8"
    expected = render_html(build_page(load_runs(filled), title="All experiments", now=datetime.now(UTC)))
    assert batch_ids(body) == [b["id"] for b in page_data(expected)["batches"]] == ["b2", "b1"]


def test_t87_query_string_is_the_same_as_root(filled: Path, live: list) -> None:
    with serving(filled, live) as httpd:
        status, _, body = get(httpd.server_address[1], "/?x=1")
    assert status == 200
    assert batch_ids(body) == ["b2", "b1"]


@pytest.mark.parametrize("path", [pytest.param("/favicon.ico", id="T88-favicon"),
                                  pytest.param("/evals.db", id="T88-evals-db")])
def test_t88_other_paths_are_404(filled: Path, live: list, path: str) -> None:
    with serving(filled, live) as httpd:
        status, _, _ = get(httpd.server_address[1], path)
    assert status == 404


@pytest.mark.parametrize("method", [pytest.param(m, id=f"T89-{m}")
                                    for m in ("POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")])
def test_t89_other_methods_are_405(filled: Path, live: list, method: str) -> None:
    with serving(filled, live) as httpd:
        port = httpd.server_address[1]
        status, _, _ = request(port, method, "/", host=f"localhost:{port}")
    assert status == 405


def test_t90_host_header_must_be_localhost_with_the_real_port(filled: Path, live: list) -> None:
    with serving(filled, live) as httpd:
        port = httpd.server_address[1]
        assert request(port, host=f"evil.example:{port}")[0] == 403
        assert request(port, host=None)[0] == 403
        assert request(port, host=f"localhost:{port}")[0] == 200
        assert request(port, host=f"127.0.0.1:{port}")[0] == 200


def test_t91_busy_port_falls_back_to_a_free_port(filled: Path, live: list, capsys) -> None:
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)   # no SO_REUSEPORT: a real conflict
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    busy = holder.getsockname()[1]
    try:
        with serving(filled, live, port=busy) as httpd:
            real = httpd.server_address[1]
            assert real != busy
            match = SERVING.search(capsys.readouterr().out)
            assert match, "no 'Serving at' line"
            assert int(match.group(2)) == real
            assert get(real)[0] == 200
    finally:
        holder.close()


def test_t92_no_browser_flag_never_opens_the_browser(filled: Path, live: list, no_browser: list,
                                                     monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    with running(lambda: cli.main([str(filled), "--no-browser"]), live) as httpd:
        assert get(httpd.server_address[1])[0] == 200
    assert no_browser == []


def test_t92_without_flag_opens_the_printed_url_once_after_bind(filled: Path, live: list, monkeypatch,
                                                                tmp_path: Path, capsys) -> None:
    import webbrowser

    monkeypatch.chdir(tmp_path)
    opened: list = []

    def fake_open(url, *args, **kwargs):
        port = int(url.rsplit(":", 1)[1].strip("/"))
        with socket.create_connection(("127.0.0.1", port), timeout=DEADLINE):   # bound already
            pass
        opened.append(url)
        return True

    monkeypatch.setattr(webbrowser, "open", fake_open)
    with running(lambda: cli.main([str(filled)]), live) as httpd:
        match = SERVING.search(capsys.readouterr().out)
    assert match, "no 'Serving at' line"
    assert opened == [match.group(1)]
    assert int(match.group(2)) == httpd.server_address[1]


def test_t93_viewing_never_writes_the_file(filled: Path, live: list) -> None:
    before = (hashlib.sha256(filled.read_bytes()).hexdigest(), filled.stat().st_mtime_ns)
    with serving(filled, live) as httpd:
        for _ in range(3):
            assert get(httpd.server_address[1])[0] == 200
    after = (hashlib.sha256(filled.read_bytes()).hexdigest(), filled.stat().st_mtime_ns)
    assert after == before


def test_t94_refresh_shows_new_runs(db: Path, live: list) -> None:
    add_batch(db)
    with serving(db, live) as httpd:
        port = httpd.server_address[1]
        first = batch_ids(get(port)[2])
        assert len(first) == 1
        add_batch(db)
        second = batch_ids(get(port)[2])
    assert len(second) == 2
    assert second[1] == first[0]   # the new batch is first, the old one moved down
    assert second[0] != first[0]


def test_t95_deleted_file_gives_500_and_server_keeps_running(filled: Path, live: list) -> None:
    with serving(filled, live) as httpd:
        port = httpd.server_address[1]
        filled.unlink()
        status, headers, body = get(port)
        assert status == 500
        assert headers["content-type"].startswith("text/plain")
        assert body   # the error text
        assert get(port)[0] == 500   # still answered


def test_t96_ctrl_c_prints_stopped_exits_0_no_traceback(filled: Path, tmp_path: Path) -> None:
    script = Path(sys.executable).parent / "agent-eval-dashboard"
    proc = subprocess.Popen([str(script), str(filled), "--no-browser"], cwd=tmp_path,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in proc.stdout] + [lines.put(None)],
                     daemon=True).start()
    try:
        seen = []
        end = time.monotonic() + 3 * DEADLINE   # process start-up included
        while time.monotonic() < end:
            try:
                line = lines.get(timeout=0.05)
            except queue.Empty:
                continue
            if line is None:
                break
            seen.append(line)
            if SERVING.search(line):
                break
        assert any(SERVING.search(s) for s in seen), (
            f"no 'Serving at' line; stdout={seen!r}, exit={proc.poll()}, stderr={proc.stderr.read() if proc.poll() is not None else ''!r}")
        proc.send_signal(signal.SIGINT)
        code = proc.wait(timeout=DEADLINE)
        rest = []
        while (line := lines.get(timeout=DEADLINE)) is not None:
            rest.append(line)
        stderr = proc.stderr.read()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert "".join(rest).rstrip().endswith("stopped")
    assert "Traceback" not in stderr
    assert code == 0


def test_t97_no_runs_exits_1_and_binds_no_port(tmp_path: Path, monkeypatch, capsys, no_browser: list) -> None:
    empty = make_db(tmp_path / "empty.db", NEW_SCHEMA)
    binds: list = []
    original = socketserver.TCPServer.server_bind
    monkeypatch.setattr(socketserver.TCPServer, "server_bind",
                        lambda self: binds.append(self) or original(self))
    monkeypatch.chdir(tmp_path)
    assert cli.main([str(empty)]) == 1
    assert "no runs found" in capsys.readouterr().err
    assert binds == []
    assert no_browser == []


def test_t98_request_log_is_off(filled: Path, live: list, capfd) -> None:
    with serving(filled, live) as httpd:
        port = httpd.server_address[1]
        capfd.readouterr()   # drop the start-up line
        assert get(port, "/favicon.ico")[0] == 404
        assert get(port)[0] == 200
        out, err = capfd.readouterr()
    assert out == ""
    assert err == ""



# ---------------------------------------------------------------- Review findings (2026-12-02)


def _wildcard_holder(family: int, address: str) -> socket.socket:
    """A listening socket on the wildcard address, like `python3 -m http.server` (no SO_REUSEADDR)."""
    holder = socket.socket(family, socket.SOCK_STREAM)
    if family == socket.AF_INET6:
        holder.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)   # dual-stack, as http.server
    holder.bind((address, 0))
    holder.listen()
    return holder


@pytest.mark.parametrize("family,address", [(socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")],
                         ids=["ipv4-wildcard", "dual-stack-wildcard"])
def test_t91_busy_port_on_wildcard_falls_back(filled: Path, live: list, capsys, family: int,
                                               address: str) -> None:
    """5.7 "If port 8000 is busy, it binds to a free port": also when the other app listens on
    0.0.0.0 or ::, not only on 127.0.0.1."""
    if family == socket.AF_INET6 and not socket.has_ipv6:
        pytest.skip("no IPv6 on this computer")
    try:
        holder = _wildcard_holder(family, address)
    except OSError as e:
        pytest.skip(f"cannot listen on {address}: {e}")
    busy = holder.getsockname()[1]
    try:
        with serving(filled, live, port=busy) as httpd:
            real = httpd.server_address[1]
            assert real != busy, f"bound the busy port {busy} next to another app's {address} listener"
            match = SERVING.search(capsys.readouterr().out)
            assert match, "no 'Serving at' line"
            assert int(match.group(2)) == real
            assert get(real)[0] == 200
    finally:
        holder.close()


def test_t91_restart_right_after_stop_keeps_the_port(filled: Path, live: list, capsys) -> None:
    """Stop the server after real requests, start it again at once: it must get the same port.
    The closed connections leave the port in TIME_WAIT. That is not "busy": no app listens there.
    Real case: serve on 8000, curl it, Ctrl+C, restart -> "Serving at http://localhost:65118"."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    with serving(filled, live, port=port) as httpd:
        assert httpd.server_address[1] == port
        assert get(port)[0] == 200   # the server closes each connection: TIME_WAIT on its side
        assert get(port)[0] == 200
    live.clear()   # running() waits for a new server in live
    capsys.readouterr()

    with serving(filled, live, port=port) as httpd:
        real = httpd.server_address[1]
        assert real == port, f"restart moved from port {port} to {real}: TIME_WAIT is not busy"
        match = SERVING.search(capsys.readouterr().out)
        assert match and int(match.group(2)) == port


def test_t95_hot_journal_message(filled: Path, tmp_path: Path, capsys) -> None:
    """A writer killed mid-transaction leaves a hot journal. The read-only reader can't roll it back.
    The message must not say "no runs found": the runs are there, the file has an unfinished write."""
    script = (
        "import os, sqlite3, sys\n"
        "conn = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
        "conn.execute('BEGIN')\n"
        "for i in range(2000):\n"
        "    conn.execute(\"INSERT INTO runs (run_id, created_at, experiment, model, harness, label, tools)"
        " VALUES (?, '2026-12-02T12:00:00Z', 'exp-a', 'm', 'h', 'l', ?)\", (f'x{i}', 'x' * 2000))\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", script, str(filled)], check=True, timeout=30)
    journal = filled.with_name(filled.name + "-journal")
    if not journal.exists() or journal.stat().st_size == 0:
        pytest.skip("this SQLite build left no hot journal")
    capsys.readouterr()
    assert cli.main([str(filled), "-o", str(tmp_path / "report.html")]) == 1
    err = capsys.readouterr().err
    assert err, "no message"
    assert "no runs found" not in err, f"a hot journal is reported as no runs: {err!r}"
