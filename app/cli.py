"""Command-line interface: run tasks, inspect runs, decide approvals, serve UI."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .server import serve
from .store import Store
from .workflow import Supervisor


def _supervisor(db_path: str) -> Supervisor:
    return Supervisor(store=Store(db_path))


def _print_run(run: dict) -> None:
    confidence = f'{run["confidence"]:.2f}' if run.get("confidence") is not None else "n/a"
    print(f'Run #{run["id"]}  state={run["state"]}  confidence={confidence}')
    print(f'Task: {run["task"]}')
    if run.get("plan"):
        print("Plan:")
        for step in run["plan"]:
            print(f"  - {step}")
    print("\nDraft:\n" + (run.get("draft") or "(none)"))
    print("\nAudit trail:")
    for event in run.get("audit", []):
        detail = f' — {event["detail"]}' if event["detail"] else ""
        print(f'  [{event["actor"]}] {event["event"]}{detail}')
    for approval in run.get("pending_approvals", []):
        print(f'\nWaiting for human approval #{approval["id"]}: {approval["reason"]}')
        print(f'  python -m app approve {approval["id"]}   |   python -m app reject {approval["id"]}')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="multi-agent-workflow-demo")
    parser.add_argument("--db", default=os.environ.get("WORKFLOW_DB", "workflow.db"),
                        help="SQLite database path (default: workflow.db)")
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="run a task through the agent workflow")
    run_cmd.add_argument("task")
    run_cmd.add_argument("--session", default="default", help="memory/session id")
    run_cmd.add_argument("--json", action="store_true", help="print JSON instead of text")

    sub.add_parser("list", help="list recent runs")
    sub.add_parser("approvals", help="list pending human approvals")

    for name in ("approve", "reject"):
        cmd = sub.add_parser(name, help=f"{name} an escalated run")
        cmd.add_argument("approval_id", type=int)

    serve_cmd = sub.add_parser("serve", help="start the web UI")
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)
    supervisor = _supervisor(args.db)

    if args.command == "run":
        run = supervisor.run_task(args.task, session_id=args.session)
        if args.json:
            print(json.dumps(run, indent=2, default=str))
        else:
            _print_run(run)
        return 0
    if args.command == "list":
        for run in supervisor.store.list_runs():
            confidence = f'{run["confidence"]:.2f}' if run["confidence"] is not None else "n/a"
            print(f'#{run["id"]}  {run["state"]:<10} confidence={confidence}  {run["task"]}')
        return 0
    if args.command == "approvals":
        pending = supervisor.store.pending_approvals()
        if not pending:
            print("No pending approvals.")
        for approval in pending:
            print(f'#{approval["id"]}  run #{approval["run_id"]}  {approval["task"]}')
            print(f'    {approval["reason"]}')
        return 0
    if args.command in ("approve", "reject"):
        run = supervisor.decide(args.approval_id, approved=(args.command == "approve"))
        if run is None:
            print(f"No pending approval #{args.approval_id}.", file=sys.stderr)
            return 1
        _print_run(run)
        return 0
    if args.command == "serve":
        serve(supervisor, host=args.host, port=args.port)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
