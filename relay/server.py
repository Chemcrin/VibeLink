"""Single-PC relay. Run behind HTTPS with the same VIBELINK_TOKEN as the PC."""
import re
import base64
import json
import os
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ["VIBELINK_TOKEN"].strip()
if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", TOKEN):
    raise ValueError("Set VIBELINK_TOKEN as described in README.md")
MAX_BODY = 16 * 1024 * 1024
PHONE_WAIT = 55.0
POLL_WAIT_MAX = 25.0

lock = threading.Condition()
pending = {}
queue = []
stats = {"polling": 0, "requests": 0, "replies": 0}


class Pending:
    __slots__ = ("id", "method", "path", "headers", "body", "event", "status", "ctype", "resp_body")

    def __init__(self, pid, method, path, headers, body):
        self.id = pid
        self.method = method
        self.path = path
        self.headers = headers
        self.body = body
        self.event = threading.Event()
        self.status = None
        self.ctype = "application/octet-stream"
        self.resp_body = b""


def forward_from_phone(method, path, headers, body):
    pid = secrets.token_hex(8)
    p = Pending(pid, method, path, headers, body)
    with lock:
        if len(pending) >= 16:
            return 503, "text/plain", b"relay busy"
        pending[pid] = p
        queue.append(pid)
        lock.notify_all()
    p.event.wait(PHONE_WAIT)
    with lock:
        pending.pop(pid, None)
        if pid in queue:
            queue.remove(pid)
    if p.status is None:
        return 504, "text/plain; charset=utf-8", b"relay timeout: PC side not connected"
    return p.status, p.ctype, p.resp_body


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status, ctype, body):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n < 0 or n > MAX_BODY:
            return None
        return self.rfile.read(n) if n > 0 else b""

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")

    def do_PATCH(self):
        self._route("PATCH")

    def do_HEAD(self):
        self._route("HEAD")

    def do_OPTIONS(self):
        self._route("OPTIONS")

    def _route(self, method):
        u = urllib.parse.urlsplit(self.path)
        path, q = u.path, urllib.parse.parse_qs(u.query)

        if method in ("GET", "HEAD") and path == "/":
            return self._send(200, "text/plain; charset=utf-8", b"VibeLink relay OK\n")

        if path == "/_vl/health":
            with lock:
                info = {"ok": True, "queued": len(queue), "pending": len(pending), "stats": dict(stats)}
            return self._send(200, "application/json", json.dumps(info).encode())

        if path == "/_vl/poll":
            if not secrets.compare_digest(self.headers.get("X-VL-Control", "").encode(), TOKEN.encode()):
                return self._send(403, "text/plain", b"forbidden")
            try:
                wait = min(float(q.get("wait", ["20"])[0] or 20), POLL_WAIT_MAX)
            except ValueError:
                wait = 20.0
            deadline = time.time() + wait
            with lock:
                stats["polling"] += 1
                try:
                    while not queue:
                        left = deadline - time.time()
                        if left <= 0:
                            break
                        lock.wait(left)
                    pid = queue.pop(0) if queue else None
                    item = pending.get(pid) if pid else None
                finally:
                    stats["polling"] -= 1
            if item is None:
                return self._send(204, "text/plain", b"")
            data = json.dumps(
                {
                    "id": item.id,
                    "method": item.method,
                    "path": item.path,
                    "headers": item.headers,
                    "body": base64.b64encode(item.body).decode(),
                }
            ).encode()
            return self._send(200, "application/json", data)

        if path == "/_vl/reply":
            if not secrets.compare_digest(self.headers.get("X-VL-Control", "").encode(), TOKEN.encode()):
                return self._send(403, "text/plain", b"forbidden")
            pid = q.get("id", [""])[0]
            try:
                status = int(q.get("status", ["200"])[0])
            except ValueError:
                status = 200
            body = self._read_body()
            if body is None:
                return self._send(413, "text/plain", b"too large")
            ctype = self.headers.get("X-VL-Content-Type", "application/octet-stream")
            with lock:
                item = pending.get(pid)
                if item is not None:
                    item.status = status
                    item.ctype = ctype
                    item.resp_body = body
                    stats["replies"] += 1
                    item.event.set()
            return self._send(200, "application/json", b'{"ok":true}')

        if method == "GET" and path == "/favicon.ico":
            return self._send(204, "image/x-icon", b"")

        body = self._read_body()
        if body is None:
            return self._send(413, "text/plain; charset=utf-8", b"request too large (relay max 16MB)")
        if not ((method == "GET" and path == "/VibeLink.apk") or
                (method == "POST" and path in {"/pair", "/state", "/screen", "/alerts", "/action",
                                                 "/upload", "/voice", "/frame", "/update", "/receive"})):
            return self._send(404, "text/plain", b"not found")
        fwd = {}
        for h in ("X-VL-Auth", "Content-Type", "Origin"):
            v = self.headers.get(h)
            if v:
                fwd[h] = v
        with lock:
            stats["requests"] += 1
        full_path = u.path + ("?" + u.query if u.query else "")
        status, ctype, rbody = forward_from_phone(method, full_path, fwd, body)
        return self._send(status, ctype, rbody)


def main():
    port = int(os.environ.get("PORT", "3000"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    print("VibeLink relay listening on", port, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
