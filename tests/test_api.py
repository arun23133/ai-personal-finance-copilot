import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from http.server import ThreadingHTTPServer

from finance_copilot import FinanceService
from finance_copilot.config import Config
from finance_copilot.demo_data import seed_demo
from finance_copilot.server import make_handler


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = FinanceService()
        seed_demo(cls.svc)
        cls.config = Config(port=0, max_body_bytes=8192)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0),
                                        make_handler(cls.svc, cls.config))
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever,
                                      daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def call(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (
            json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_health_and_security_headers(self):
        status, headers, body = self.call("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "ok")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'self'",
                      headers["Content-Security-Policy"])

    def test_ui_served_with_escaping_and_disclaimer(self):
        status, headers, body = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        text = body.decode()
        self.assertIn("const esc", text)
        self.assertIn("not financial advice", text)

    def test_full_flow_over_http(self):
        status, _, body = self.call("POST", "/api/accounts", {
            "name": "HTTP Checking (fictional)", "type": "checking",
            "opening_balance": 5000})
        self.assertEqual(status, 201)
        account = json.loads(body)
        status, _, body = self.call("POST", "/api/transactions", {
            "account_id": account["id"], "date": date.today().isoformat(),
            "description": "Salary credit", "amount": 80000})
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body)["category"], "income")
        status, _, body = self.call("POST", "/api/budgets", {
            "category": "dining", "monthly_limit": 5000})
        self.assertEqual(status, 201)
        status, _, body = self.call("GET", "/api/budgets")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["budgets"])
        status, _, body = self.call("POST", "/api/what-if", {
            "monthly_saving": 10000, "years": 10, "annual_return": 0.08})
        self.assertEqual(status, 200)
        self.assertIn("not financial advice", json.loads(body)["disclaimer"])

    def test_import_endpoints(self):
        status, _, body = self.call("GET", "/api/accounts")
        account_id = json.loads(body)[0]["id"]
        status, _, body = self.call("POST", "/api/transactions/import", [
            {"account_id": account_id, "date": date.today().isoformat(),
             "description": "HTTP imported grocery", "amount": -777}])
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body)["imported"], 1)
        csv_text = ("date,description,amount\n"
                    f"{date.today().isoformat()},HTTP csv coffee cafe,-250\n")
        status, _, body = self.call("POST", "/api/transactions/import-csv",
                                    {"csv": csv_text,
                                     "account_id": account_id})
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body)["imported"], 1)

    def test_insights_and_recurring_endpoints(self):
        for path in ("/api/insights", "/api/recurring", "/api/net-worth",
                     "/api/goals", "/api/rules"):
            status, _, body = self.call("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(json.loads(body))

    def test_typed_errors(self):
        status, _, _ = self.call("POST", "/api/transactions", {
            "account_id": "ACC-9999", "date": date.today().isoformat(),
            "description": "x", "amount": -1})
        self.assertEqual(status, 404)
        status, _, _ = self.call("POST", "/api/accounts", {"name": "x",
                                                           "type": "vault"})
        self.assertEqual(status, 422)
        status, _, _ = self.call("GET", "/api/nope")
        self.assertEqual(status, 404)

    def test_nan_bool_body_cap_bad_json(self):
        raw = (b'{"name":"NaN Acct","type":"checking",'
               b'"opening_balance":NaN}')
        status, _, _ = self.call("POST", "/api/accounts", raw=raw)
        self.assertEqual(status, 422)
        status, _, _ = self.call("POST", "/api/accounts", {
            "name": "Bool Acct", "opening_balance": True})
        self.assertEqual(status, 422)
        status, _, _ = self.call("POST", "/api/accounts", raw=b"x" * 9000)
        self.assertEqual(status, 422)
        status, _, _ = self.call("POST", "/api/accounts", raw=b"{not json")
        self.assertEqual(status, 422)


if __name__ == "__main__":
    unittest.main()
