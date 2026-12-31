import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .config import Config
from .errors import FinanceError, ValidationError
from .service import FinanceService
from .store import JsonStore

log = logging.getLogger("finance_copilot.server")
WEB = Path(__file__).parent / "web" / "index.html"


def make_handler(svc, config):
    class Handler(BaseHTTPRequestHandler):
        server_version = "FinanceCopilot/1.0"

        def log_message(self, fmt, *args):
            log.info("%s - %s", self.address_string(), fmt % args)

        def _send(self, code, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _body(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValidationError("invalid Content-Length")
            if n < 0 or n > config.max_body_bytes:
                raise ValidationError("request body too large")
            if n == 0:
                return {}
            try:
                return json.loads(self.rfile.read(n))
            except json.JSONDecodeError:
                raise ValidationError("body must be valid JSON")

        def _dispatch(self, method):
            u = urlparse(self.path)
            path = u.path.rstrip("/") or "/"
            q = parse_qs(u.query)
            parts = [unquote(x) for x in path.split("/") if x]
            try:
                if method == "GET":
                    if path == "/":
                        return self._send(200, WEB.read_bytes(),
                                          "text/html; charset=utf-8")
                    if path == "/health":
                        return self._send(200, {"status": "ok",
                                                **svc.analytics()})
                    if path == "/api/analytics":
                        return self._send(200, svc.analytics(
                            q.get("month", [None])[0]))
                    if path == "/api/insights":
                        return self._send(200, svc.insights(
                            q.get("as_of", [None])[0]))
                    if path == "/api/accounts":
                        return self._send(200, svc.list_accounts())
                    if path == "/api/net-worth":
                        return self._send(200, svc.net_worth())
                    if path == "/api/transactions":
                        raw_limit = q.get("limit", ["200"])[0]
                        try:
                            limit = int(raw_limit)
                        except ValueError:
                            raise ValidationError("limit must be an integer")
                        return self._send(200, svc.list_transactions(
                            q.get("account_id", [None])[0],
                            q.get("category", [None])[0],
                            q.get("month", [None])[0], limit))
                    if path == "/api/budgets":
                        return self._send(200, svc.budget_status(
                            q.get("month", [None])[0]))
                    if path == "/api/goals":
                        return self._send(200, svc.list_goals(
                            q.get("as_of", [None])[0]))
                    if path == "/api/recurring":
                        return self._send(200, svc.recurring())
                    if path == "/api/rules":
                        return self._send(200, svc.list_rules())
                elif method == "POST":
                    data = self._body()
                    if path == "/api/transactions/import":
                        items = data if isinstance(data, list) else \
                            data.get("transactions") if isinstance(data, dict) \
                            else None
                        return self._send(201, svc.import_transactions(items))
                    if not isinstance(data, dict):
                        raise ValidationError("request body must be a JSON object")
                    if path == "/api/accounts":
                        return self._send(201, svc.create_account(data))
                    if path == "/api/transactions":
                        return self._send(201, svc.add_transaction(data))
                    if path == "/api/transactions/import-csv":
                        return self._send(201, svc.import_csv(
                            data.get("csv"), data.get("account_id")))
                    if path == "/api/rules":
                        return self._send(201, svc.add_rule(data))
                    if path == "/api/recategorise":
                        return self._send(200, svc.recategorise(
                            data.get("only_uncategorised", True)))
                    if path == "/api/budgets":
                        return self._send(201, svc.set_budget(data))
                    if path == "/api/goals":
                        return self._send(201, svc.create_goal(data))
                    if path == "/api/what-if":
                        return self._send(200, svc.what_if(data))
                    if len(parts) == 4 and parts[:2] == ["api", "goals"] \
                            and parts[3] == "contribute":
                        return self._send(200, svc.contribute_goal(parts[2], data))
                elif method == "DELETE":
                    if len(parts) == 3 and parts[:2] == ["api", "budgets"]:
                        return self._send(200, svc.delete_budget(parts[2]))
                return self._send(404, {"error": "not found", "path": path})
            except FinanceError as e:
                return self._send(e.status, {"error": str(e)})
            except Exception:
                log.exception("unhandled")
                return self._send(500, {"error": "internal error"})

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler


def serve(config=None, seed=False):
    config = config or Config.from_env()
    svc = FinanceService(JsonStore(config.data_path))
    if seed:
        from .demo_data import seed_demo
        print("Demo seed:", json.dumps(seed_demo(svc)["analytics"]))
    httpd = ThreadingHTTPServer((config.host, config.port),
                                make_handler(svc, config))
    print(f"AI personal finance copilot on http://{config.host}:{config.port}"
          "  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
