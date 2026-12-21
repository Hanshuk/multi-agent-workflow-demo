import tempfile
import unittest
from pathlib import Path

from app.agents import ResearcherAgent
from app.store import Store
from app.tools import DocumentSearch
from app.workflow import Supervisor

DOCS = Path(__file__).resolve().parent.parent / "data" / "docs"


def make_supervisor(**kwargs) -> Supervisor:
    return Supervisor(store=Store(":memory:"), docs_dir=DOCS, **kwargs)


class WorkflowTests(unittest.TestCase):
    def test_grounded_task_completes_with_audit_trail(self):
        run = make_supervisor().run_task(
            "How should membership billing handle payment webhooks and failed payments?"
        )
        self.assertEqual(run["state"], "COMPLETED")
        self.assertGreaterEqual(run["confidence"], 0.65)
        self.assertIn("membership-billing.md", run["draft"])
        events = [e["event"] for e in run["audit"]]
        for expected in ("state:PLANNING", "state:RESEARCHING", "state:DRAFTING",
                         "state:REVIEWING", "state:COMPLETED", "tool:document_search"):
            self.assertIn(expected, events)

    def test_calculator_tool_is_used_and_logged(self):
        run = make_supervisor().run_task(
            "Membership billing: what is 1200 / 12 per month?"
        )
        self.assertIn("1200 / 12 = 100", run["draft"])
        self.assertIn("tool:calculator", [e["event"] for e in run["audit"]])

    def test_ungrounded_task_escalates_to_human_queue(self):
        supervisor = make_supervisor()
        run = supervisor.run_task("Explain quantum chromodynamics lattice gauge theory")
        self.assertEqual(run["state"], "ESCALATED")
        self.assertLess(run["confidence"], 0.65)
        self.assertEqual(len(run["pending_approvals"]), 1)
        self.assertEqual(len(supervisor.store.pending_approvals()), 1)

    def test_human_approve_and_reject(self):
        supervisor = make_supervisor()
        run = supervisor.run_task("Explain quantum chromodynamics lattice gauge theory")
        approval_id = run["pending_approvals"][0]["id"]
        decided = supervisor.decide(approval_id, approved=True)
        self.assertEqual(decided["state"], "APPROVED")
        self.assertEqual(supervisor.store.pending_approvals(), [])
        # Deciding twice is a no-op, not an error or a state flip.
        self.assertIsNone(supervisor.decide(approval_id, approved=False))

        run2 = supervisor.run_task("Describe Martian geology and rover telemetry")
        rejected = supervisor.decide(run2["pending_approvals"][0]["id"], approved=False)
        self.assertEqual(rejected["state"], "REJECTED")

    def test_flaky_tool_is_retried_then_succeeds(self):
        class FlakyResearcher(ResearcherAgent):
            def __init__(self):
                super().__init__(DocumentSearch(DOCS))
                self.calls = 0

            def run(self, state):
                self.calls += 1
                if self.calls < 3:
                    raise ConnectionError("search backend unavailable")
                return super().run(state)

        supervisor = make_supervisor(researcher=FlakyResearcher())
        run = supervisor.run_task("How should membership billing handle payment webhooks?")
        self.assertEqual(run["state"], "COMPLETED")
        events = [e["event"] for e in run["audit"]]
        self.assertEqual(events.count("retry:failed"), 2)
        self.assertIn("retry:succeeded", events)

    def test_persistent_tool_failure_marks_run_failed(self):
        class BrokenResearcher(ResearcherAgent):
            def __init__(self):
                super().__init__(DocumentSearch(DOCS))

            def run(self, state):
                raise ConnectionError("always down")

        run = make_supervisor(researcher=BrokenResearcher()).run_task("Anything")
        self.assertEqual(run["state"], "FAILED")

    def test_session_memory_is_recalled_on_follow_up(self):
        supervisor = make_supervisor()
        supervisor.run_task(
            "How should membership billing handle payment webhooks?", session_id="s1"
        )
        memory = supervisor.store.recall("s1")
        self.assertIn("last_task", memory)
        follow_up = supervisor.run_task(
            "And how are support tickets escalated to a human?", session_id="s1"
        )
        self.assertIn("From earlier in this session", follow_up["draft"])

    def test_state_persists_in_sqlite_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "workflow.db"
            Supervisor(store=Store(db), docs_dir=DOCS).run_task(
                "How should membership billing handle payment webhooks?"
            )
            reopened = Supervisor(store=Store(db), docs_dir=DOCS)
            runs = reopened.store.list_runs()
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs[0]["state"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
