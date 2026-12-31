"""A tiny web server for this computer only. Nothing is sent outside."""
import json
import mimetypes
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .recording import RecordingError
from .service import Service

WEB = Path(__file__).parent / "web"
MAX_UPLOAD = 200 * 1024 * 1024
mimetypes.add_type("font/woff2", ".woff2"); mimetypes.add_type("text/javascript", ".js")


def handler(service, port_of):
    class H(BaseHTTPRequestHandler):
        server_version = "LocalApp"

        def log_message(self, *a):
            pass

        def _send(self, code, body, kind="application/json", extra=()):
            if not isinstance(body, bytes):
                body = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text") or "json" in kind else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)

        def _local(self):
            """Only pages opened from this computer may talk to the program."""
            ok = self.headers.get("Host", "") in (f"127.0.0.1:{port_of()}", f"localhost:{port_of()}")
            if not ok:
                self._send(403, {"error": "Open this page from this computer."})
            return ok

        def _length(self, q):
            return max(5, min(200, int(q.get("length", ["25"])[0])))

        def do_GET(self):
            self._safely(self._get)

        def do_POST(self):
            self._safely(self._post)

        def _safely(self, work):
            if not self._local():
                return
            try:
                work()
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                traceback.print_exc()
                self._send(500, {"error": "Something went wrong inside the software. The details are in its black window."})

        def _get(self):
            u = urlparse(self.path); q = parse_qs(u.query)
            try:
                if u.path == "/api/report":
                    return self._send(200, service.report(self._length(q)))
                if u.path == "/api/spot":
                    return self._send(200, service.spot(int(q["id"][0])))
                if u.path == "/api/defects":
                    return self._send(200, service.defects())
                if u.path == "/api/defects.csv":
                    return self._send(200, service.defects_csv(), "text/csv", [("Content-Disposition", "attachment; filename=recorded-defects.csv")])
                if u.path == "/api/list.csv":
                    return self._send(200, service.csv(self._length(q)), "text/csv", [("Content-Disposition", "attachment; filename=spots-to-check.csv")])
            except (ValueError, KeyError) as e:
                return self._send(400, {"error": str(e) or "Bad request."})
            f = (WEB / ("index.html" if u.path == "/" else u.path.lstrip("/"))).resolve()
            if WEB.resolve() not in f.parents or not f.is_file():
                return self._send(404, {"error": "Not found."})
            self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

        def _post(self):
            if self.headers.get("X-Local-App") != "1":
                return self._send(403, {"error": "Open this page from this computer."})
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                self.close_connection = True
                return self._send(413, {"error": "These files are over 200 MB in total. Load one section at a time."})
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/load":
                    service.load(d["files"])
                elif self.path == "/api/demo":
                    service.demo()
                elif self.path == "/api/level":
                    service.set_level(float(d["percent"]))
                elif self.path == "/api/mark":
                    service.set_mark(int(d["id"]), str(d["mark"]))
                else:
                    return self._send(404, {"error": "Not found."})
                self._send(200, {"ok": True})
            except RecordingError as e:
                self._send(400, {"error": str(e)})
            except (ValueError, KeyError, TypeError) as e:
                self._send(400, {"error": f"Could not do that. {e}"})
    return H


def start(port=8177, data_dir="data"):
    service = Service(data_dir)
    for p in range(port, port + 20):
        try:
            box = {}
            s = ThreadingHTTPServer(("127.0.0.1", p), handler(service, lambda: box["s"].server_address[1])); box["s"] = s
            return s, service
        except OSError:
            continue
    raise SystemExit("Could not find a free port. Close other copies of the software and try again.")
