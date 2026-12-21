import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from app.server import make_handler
from app.store import Store
from app.workflow import Supervisor

DOCS = Path(__file__).resolve().parent.parent / "data" / "docs"


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        supervisor = Supervisor(store=Store(":memory:"), docs_dir=DOCS)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(supervisor))
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.status, resp.read().decode()

    def test_health_and_homepage(self):
        status, body = self._get("/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok"})
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("Multi-Agent Workflow Demo", body)

    def test_run_via_json_api(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/run",
            data=json.dumps(
                {"task": "How should membership billing handle payment webhooks?"}
            ).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as resp:
            payload = json.loads(resp.read().decode())
        self.assertEqual(payload["state"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
