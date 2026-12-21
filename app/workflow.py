"""Supervisor: an explicit state machine that routes between agents.

This mirrors a LangGraph-style architecture — named nodes (agents), shared
state, conditional edges (confidence routing, retry, escalation) — but is
implemented directly with the standard library so the demo runs anywhere
with zero dependencies. The README maps each piece to its LangGraph
equivalent if you want to port it.

States: RECEIVED -> PLANNING -> RESEARCHING -> DRAFTING -> REVIEWING
        -> COMPLETED            (confidence high enough)
        -> ESCALATED            (confidence low; waits in approval queue)
        -> APPROVED / REJECTED  (human decision on an escalated run)
        -> FAILED               (a tool kept failing after retries)
"""
from __future__ import annotations

from pathlib import Path

from .agents import (
    MockModel,
    PlannerAgent,
    ResearcherAgent,
    ReviewerAgent,
    WorkflowState,
    WriterAgent,
)
from .store import Store
from .tools import DocumentSearch

DEFAULT_DOCS = Path(__file__).resolve().parent.parent / "data" / "docs"

CONFIDENCE_THRESHOLD = 0.65
MAX_TOOL_RETRIES = 2
MAX_REVISIONS = 1


class Supervisor:
    def __init__(
        self,
        store: Store | None = None,
        docs_dir: str | Path | None = None,
        confidence_threshold: float = CONFIDENCE_THRESHOLD,
        researcher: ResearcherAgent | None = None,
    ):
        self.store = store or Store()
        self.threshold = confidence_threshold
        model = MockModel()
        self.planner = PlannerAgent(model)
        self.researcher = researcher or ResearcherAgent(DocumentSearch(docs_dir or DEFAULT_DOCS))
        self.writer = WriterAgent(model)
        self.reviewer = ReviewerAgent()

    # -- helpers ------------------------------------------------------------
    def _transition(self, run_id: int, state: str, actor: str, detail: str = "") -> None:
        self.store.update_run(run_id, state=state)
        self.store.audit(run_id, actor, f"state:{state}", detail)

    def _call_with_retry(self, run_id: int, actor: str, fn, state: WorkflowState) -> WorkflowState:
        """Retry a flaky agent/tool call; every attempt lands in the audit log."""
        last_error: Exception | None = None
        for attempt in range(1, MAX_TOOL_RETRIES + 2):
            try:
                result = fn(state)
                if attempt > 1:
                    self.store.audit(run_id, actor, "retry:succeeded", f"attempt {attempt}")
                return result
            except Exception as exc:  # tool failure: log, retry, then give up
                last_error = exc
                self.store.audit(run_id, actor, "retry:failed", f"attempt {attempt}: {exc}")
        raise RuntimeError(f"{actor} failed after {MAX_TOOL_RETRIES + 1} attempts: {last_error}")

    # -- main entry point -----------------------------------------------------
    def run_task(self, task: str, session_id: str = "default") -> dict:
        run_id = self.store.create_run(task)
        state = WorkflowState(
            task=task,
            session_id=session_id,
            memory=self.store.recall(session_id),
        )
        self.store.audit(run_id, "supervisor", "run:received", task)

        try:
            self._transition(run_id, "PLANNING", "supervisor", "handoff -> planner")
            state = self.planner.run(state)
            self.store.update_run(run_id, plan=state.plan)
            self.store.audit(run_id, "planner", "plan:created", " | ".join(state.plan))

            self._transition(run_id, "RESEARCHING", "supervisor", "handoff -> researcher")
            state = self._call_with_retry(run_id, "researcher", self.researcher.run, state)
            sources = ", ".join(f"{h.source} ({h.score:.2f})" for h in state.hits) or "none"
            self.store.audit(run_id, "researcher", "tool:document_search", sources)
            if state.calculation:
                self.store.audit(run_id, "researcher", "tool:calculator", state.calculation)

            while True:
                self._transition(run_id, "DRAFTING", "supervisor", "handoff -> writer")
                state = self.writer.run(state)
                self.store.update_run(run_id, draft=state.draft)

                self._transition(run_id, "REVIEWING", "supervisor", "handoff -> reviewer")
                state = self.reviewer.run(state)
                self.store.update_run(run_id, confidence=state.confidence)
                self.store.audit(
                    run_id, "reviewer", "review:scored",
                    f"confidence={state.confidence:.2f}; " + "; ".join(state.review_notes),
                )

                if state.confidence >= self.threshold:
                    self._transition(run_id, "COMPLETED", "supervisor",
                                     f"confidence {state.confidence:.2f} >= {self.threshold:.2f}")
                    break
                if state.revision < MAX_REVISIONS and state.hits:
                    # Conditional edge back to the writer for one revision pass.
                    state.revision += 1
                    self.store.audit(run_id, "supervisor", "route:revise",
                                     "low confidence but sources exist; one revision pass")
                    continue
                reason = (
                    f"confidence {state.confidence:.2f} below threshold {self.threshold:.2f}: "
                    + "; ".join(state.review_notes)
                )
                approval_id = self.store.enqueue_approval(run_id, reason)
                self._transition(run_id, "ESCALATED", "supervisor",
                                 f"human approval required (approval #{approval_id})")
                break
        except RuntimeError as exc:
            self._transition(run_id, "FAILED", "supervisor", str(exc))

        # Remember the last task/answer per session so follow-ups have context.
        self.store.remember(session_id, "last_task", task)
        run = self.store.get_run(run_id)
        if run and run["state"] in ("COMPLETED", "ESCALATED"):
            self.store.remember(session_id, "last_draft_preview", state.draft[:160])
        return self.describe(run_id)

    # -- human decisions --------------------------------------------------------
    def decide(self, approval_id: int, approved: bool, decided_by: str = "human") -> dict | None:
        decision = self.store.decide_approval(approval_id, approved, decided_by)
        if decision is None:
            return None
        run_id = decision["run_id"]
        new_state = "APPROVED" if approved else "REJECTED"
        self._transition(run_id, new_state, decided_by,
                         f"approval #{approval_id} {decision['status']}")
        return self.describe(run_id)

    # -- reporting ----------------------------------------------------------------
    def describe(self, run_id: int) -> dict:
        run = self.store.get_run(run_id)
        if run is None:
            raise KeyError(f"no run {run_id}")
        run["audit"] = self.store.audit_for(run_id)
        run["pending_approvals"] = [
            a for a in self.store.pending_approvals() if a["run_id"] == run_id
        ]
        return run
