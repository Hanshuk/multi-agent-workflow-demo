"""Tiny web UI + JSON API on the standard library http.server.

No framework dependency: the point of the demo is the workflow, and this
keeps `python -m app serve` working on a bare Python install. In a real
build this layer would be FastAPI/Flask behind proper auth.
"""
from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .workflow import Supervisor

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Multi-Agent Workflow Demo</title>
<style>
 body {{ font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 860px; padding: 0 1rem; }}
 .card {{ border: 1px solid #ddd; border-radius: 8px; padding: 1rem; margin: 1rem 0; }}
 .state {{ font-weight: 700; }} pre {{ white-space: pre-wrap; background: #f7f7f7; padding: .75rem; }}
 input[type=text] {{ width: 70%; padding: .5rem; }} button {{ padding: .5rem 1rem; }}
 .muted {{ color: #666; font-size: .9em; }}
</style></head><body>
<h1>Multi-Agent Workflow Demo</h1>
<p class="muted">Supervisor &rarr; planner &rarr; researcher (tools) &rarr; writer &rarr; reviewer.
Low-confidence drafts wait in the human approval queue. Simulated model, local documents only.</p>
<form method="post" action="/run">
 <input type="text" name="task" placeholder="e.g. How should membership billing handle payment webhooks?" required>
 <button type="submit">Run task</button>
</form>
{approvals}
{runs}
</body></html>"""


def _render(supervisor: Supervisor) -> str:
    approvals = supervisor.store.pending_approvals()
    approval_html = ""
    if approvals:
        items = []
        for a in approvals:
            items.append(
                f'<div class="card"><p><span class="state">Approval #{a["id"]}</span> '
                f'for run #{a["run_id"]}: {html.escape(a["task"])}</p>'
                f'<p class="muted">{html.escape(a["reason"])}</p>'
                f'<pre>{html.escape(a["draft"])}</pre>'
                f'<form method="post" action="/approve" style="display:inline">'
                f'<input type="hidden" name="id" value="{a["id"]}">'
                f'<button type="submit">Approve</button></form> '
                f'<form method="post" action="/reject" style="display:inline">'
                f'<input type="hidden" name="id" value="{a["id"]}">'
                f'<button type="submit">Reject</button></form></div>'
            )
        approval_html = "<h2>Human approval queue</h2>" + "".join(items)

    run_items = []
    for run in supervisor.store.list_runs(limit=10):
        audit = supervisor.store.audit_for(run["id"])
        trail = " &rarr; ".join(
            html.escape(e["event"].removeprefix("state:")) for e in audit if e["event"].startswith("state:")
        )
        confidence = f'{run["confidence"]:.2f}' if run["confidence"] is not None else "n/a"
        run_items.append(
            f'<div class="card"><p>Run #{run["id"]} '
            f'<span class="state">{html.escape(run["state"])}</span> '
            f'<span class="muted">confidence {confidence}</span></p>'
            f'<p>{html.escape(run["task"])}</p><p class="muted">{trail}</p>'
            f'<pre>{html.escape(run["draft"])}</pre></div>'
        )
    runs_html = "<h2>Recent runs</h2>" + ("".join(run_items) or "<p>No runs yet.</p>")
    return PAGE.format(approvals=approval_html, runs=runs_html)


def make_handler(supervisor: Supervisor):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep demo output clean
            pass

        def _send(self, body: str, content_type: str = "text/html; charset=utf-8", status: int = 200):
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _redirect_home(self):
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                self._send(_render(supervisor))
            elif path == "/api/runs":
                self._send(json.dumps(supervisor.store.list_runs()), "application/json")
            elif path == "/api/approvals":
                self._send(json.dumps(supervisor.store.pending_approvals()), "application/json")
            elif path == "/health":
                self._send(json.dumps({"status": "ok"}), "application/json")
            else:
                self._send("not found", status=404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8")
            path = urlparse(self.path).path
            if self.headers.get("Content-Type", "").startswith("application/json"):
                payload = json.loads(raw or "{}")
                if path == "/api/run":
                    result = supervisor.run_task(str(payload.get("task", "")).strip())
                    self._send(json.dumps(result, default=str), "application/json")
                    return
                self._send(json.dumps({"error": "unknown endpoint"}), "application/json", 404)
                return
            form = parse_qs(raw)
            if path == "/run":
                task = form.get("task", [""])[0].strip()
                if task:
                    supervisor.run_task(task)
                self._redirect_home()
            elif path in ("/approve", "/reject"):
                approval_id = int(form.get("id", ["0"])[0])
                supervisor.decide(approval_id, approved=(path == "/approve"))
                self._redirect_home()
            else:
                self._send("not found", status=404)

    return Handler


def serve(supervisor: Supervisor, host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(supervisor))
    print(f"Serving on http://{host}:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
