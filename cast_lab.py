import argparse
import json
import os
import select
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from records.service import create_server


ROOT = Path(__file__).resolve().parent


def call(url, method, path, body=None):
    address = urlsplit(url)
    connection = HTTPConnection(address.hostname, address.port, timeout=5)
    try:
        payload = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        connection.request(method, path, payload, {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            return response.status, json.load(response)
    finally:
        connection.close()


def serve(host, port, db):
    if host != "127.0.0.1":
        raise ValueError("the rehearsal service only listens on 127.0.0.1")
    with create_server(db, port=port) as server:
        class Handler(server.RequestHandlerClass):
            def do_GET(self):
                if self.path == "/health":
                    self._respond(200, {"ready": True})
                else:
                    super().do_GET()

        server.RequestHandlerClass = Handler
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


class Process:
    def __init__(self, database, side, site_url="", policy=None):
        self.database = database
        self.side = side
        self.site_url = site_url
        self.policy = policy
        self.child = None
        self.url = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *unused):
        self.stop()

    def start(self):
        if self.child is not None:
            raise RuntimeError("service already started")
        env = dict(os.environ, CAST_SIDE=self.side, CAST_SITE_URL=self.site_url)
        if self.policy is not None:
            env['CAST_POLICY'] = self.policy
        child = subprocess.Popen(
            [sys.executable, "-B", str(ROOT / "cast_lab.py"), "serve",
             "--db", str(self.database), "--port", "0"],
            cwd=ROOT, env=env, stdout=subprocess.PIPE,
        )
        self.child = child
        try:
            if not select.select([child.stdout], [], [], 5)[0]:
                raise RuntimeError("service did not report its address")
            self.url = child.stdout.readline().decode("utf-8").strip()
            if not self.url.startswith("http://127.0.0.1:"):
                raise RuntimeError("service did not start on loopback")
            if call(self.url, "GET", "/health") != (200, {"ready": True}):
                raise RuntimeError("service did not become ready")
        except BaseException:
            self.stop()
            raise

    def stop(self):
        child, self.child = self.child, None
        self.url = None
        if child is None:
            return
        try:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        finally:
            child.stdout.close()

    def restart(self):
        self.stop()
        self.start()


class Gate:
    def __init__(self, mode):
        self.mode = mode
        self.arrived = threading.Event()
        self.release = threading.Event()
        self.forwarded = threading.Event()


class Relay:
    def __init__(self, upstream):
        self.upstream = urlsplit(upstream)
        self._lock = threading.Lock()
        self._next_gate = None

    def arm(self, mode):
        if mode not in {"hold", "drop"}:
            raise ValueError("expected hold or drop")
        with self._lock:
            if self._next_gate is not None:
                raise RuntimeError("one request is already armed")
            self._next_gate = Gate(mode)
            return self._next_gate

    def __enter__(self):
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *unused):
                pass

            def do_GET(self):
                relay.forward(self)

            do_POST = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        self.worker.start()
        return self

    def __exit__(self, *unused):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()

    def forward(self, handler):
        with self._lock:
            gate, self._next_gate = self._next_gate, None
        if gate is not None:
            gate.arrived.set()
            if gate.mode == "hold" and not gate.release.wait(5):
                return self.respond(handler, 504, "application/json", b"{\"error\":\"fixture_hold_timeout\"}")
        excluded = {"host", "connection", "proxy-connection", "transfer-encoding", "content-length"}
        headers = {key: value for key, value in handler.headers.items() if key.lower() not in excluded}
        size = int(handler.headers.get("Content-Length", 0))
        body = handler.rfile.read(size) if size else None
        connection = HTTPConnection(self.upstream.hostname, self.upstream.port, timeout=5)
        try:
            connection.request(handler.command, handler.path, body, headers)
            with connection.getresponse() as response:
                data = response.read()
                status = response.status
                content_type = response.getheader("Content-Type", "application/json")
        except OSError:
            return self.respond(handler, 502, "application/json", b"{\"error\":\"fixture_peer_unavailable\"}")
        finally:
            connection.close()
        if gate is not None:
            gate.forwarded.set()
            if gate.mode == "drop":
                handler.close_connection = True
                return
        self.respond(handler, status, content_type, data)

    @staticmethod
    def respond(handler, status, content_type, data):
        try:
            handler.send_response(status)
            handler.send_header("Content-Type", content_type)
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def check():
    sample = json.loads((ROOT / "samples" / "cast.json").read_text(encoding="utf-8"))
    seed = sample["import"]
    script = seed["script"]
    publish = {"script": script, "base": None, "actions": []}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        with Process(root / "site.sqlite3", "site") as site, Relay(site.url) as relay:
            with Process(root / "office.sqlite3", "office", relay.url) as office:
                assert call(office.url, "POST", "/import", seed)[0] == 200
                assert call(office.url, "GET", f"/history/{script}") == (200, {"script": script, "batches": []})
                hold = relay.arm("hold")
                with ThreadPoolExecutor(max_workers=1) as executor:
                    request = executor.submit(call, relay.url, "POST", "/import", seed)
                    try:
                        assert hold.arrived.wait(3)
                        assert call(site.url, "GET", f"/history/{script}")[0] == 404
                    finally:
                        hold.release.set()
                    assert request.result()[0] == 200 and hold.forwarded.is_set()
                loss = relay.arm("drop")
                try:
                    call(relay.url, "POST", "/publish", publish)
                except RemoteDisconnected:
                    assert loss.forwarded.is_set()
                else:
                    raise AssertionError("relay did not discard the publication response")
                assert call(office.url, "GET", f"/revisions/{script}/current")[0] == 404
            site.restart()
            status, observed = call(site.url, "GET", f"/revisions/{script}/current")
            assert status == 200 and observed["revision"] == 1
            assert [line["text"] for line in observed["scenes"][0]["lines"]] == ["进门", "停步"]
            print(json.dumps(observed, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Local HTTP test fixture for the rehearsal service")
    commands = parser.add_subparsers(dest="command", required=True)
    launch = commands.add_parser("serve")
    launch.add_argument("--host", default="127.0.0.1")
    launch.add_argument("--port", type=int, default=8765)
    launch.add_argument("--db", default="rehearsal.sqlite3")
    commands.add_parser("check")
    args = parser.parse_args()
    if args.command == "check":
        check()
    else:
        serve(args.host, args.port, args.db)


if __name__ == "__main__":
    main()
