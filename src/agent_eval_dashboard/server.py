"""Part 3: the local server. Serves the same page as the -o file, made again on every refresh."""

from __future__ import annotations

import errno
import socket
import sys
import webbrowser
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from agent_eval_dashboard import report

HOST = "127.0.0.1"   # this computer only, never 0.0.0.0


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True   # like HTTPServer: a port left in TIME_WAIT by a quick restart is free
    allow_reuse_port = False

    def handle_error(self, request, client_address) -> None:
        """A browser that drops a connection (a fast refresh) is normal: print nothing."""
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)


def _someone_listens(port: int) -> bool:
    """True when a real server answers on this port (also one on 0.0.0.0 or ::, which bind() would not see)."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.2)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:   # for example no IPv6 on this computer: skip it
            continue
    return False


def _make_handler(db_path: str | Path, experiment: str | None, title: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        """Exactly one page at "/". Nothing else: no files, no JSON, no writes."""

        def _answer(self) -> None:
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
                return self._send(403, "text/plain", "forbidden: wrong Host header")   # DNS rebinding
            if self.command != "GET":
                return self._send(405, "text/plain", "method not allowed")
            if urlsplit(self.path).path != "/":
                return self._send(404, "text/plain", "not found")
            try:   # read the file again on every request, read-only
                runs = report.load_runs(db_path, experiment)
                page = report.render_html(report.build_page(runs, title=title, now=datetime.now(UTC)))
            except Exception as e:   # for example the file was deleted: answer, keep serving
                return self._send(500, "text/plain", f"agent-eval-dashboard: {e}")
            self._send(200, "text/html", page)

        def _send(self, status: int, kind: str, text: str) -> None:
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if status == 405:
                self.send_header("Allow", "GET")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _answer

        def log_message(self, format: str, *args) -> None:   # noqa: A002 - the base class name
            """No per-request log lines."""

    return Handler


def serve(db_path: str | Path, experiment: str | None = None, *, port: int = 8000,
          open_browser: bool = True) -> None:
    """Serve the page at http://localhost:<port> until Ctrl+C.

    Raises:
        report.NoRunsFound / report.OldDatabase: at start, before any port is bound.
    """
    report.load_runs(db_path, experiment)   # fail early: no runs or an old file -> no port bound
    handler = _make_handler(db_path, experiment, experiment or "All experiments")
    try:
        if port != 0 and _someone_listens(port):
            raise OSError(errno.EADDRINUSE, "port is busy")
        httpd = _Server((HOST, port), handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        httpd = _Server((HOST, 0), handler)   # the port is busy: take any free one
    url = f"http://localhost:{httpd.server_address[1]}"
    try:
        if open_browser:
            webbrowser.open(url)
        print(f"Serving at {url}  (Ctrl+C to stop)", flush=True)
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("stopped", flush=True)
    finally:
        httpd.server_close()
