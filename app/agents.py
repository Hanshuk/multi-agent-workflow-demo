"""The agents: planner, researcher, writer, reviewer.

Each agent is a small deterministic function over shared state — the same
shape a LangGraph node has (state in, state update out). The "model" is a
mock: extractive, rule-based, and honest about it. Swap ``MockModel`` for a
real LLM client behind the same interface to make the agents generative;
nothing else in the workflow needs to change.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .tools import DocumentSearch, SearchHit, calculate, extract_math_expression


@dataclass
class WorkflowState:
    """Shared state passed between agents (the graph state, in LangGraph terms)."""

    task: str
    session_id: str = "default"
    memory: dict[str, str] = field(default_factory=dict)
    plan: list[str] = field(default_factory=list)
    hits: list[SearchHit] = field(default_factory=list)
    calculation: str | None = None
    draft: str = ""
    confidence: float = 0.0
    review_notes: list[str] = field(default_factory=list)
    revision: int = 0


class MockModel:
    """Deterministic stand-in for an LLM. No network, no API key, no claims."""

    name = "mock-extractive-v1 (simulated)"

    def plan(self, task: str, memory: dict[str, str]) -> list[str]:
        steps = [f"Research local documents for: {task}"]
        if extract_math_expression(task):
            steps.append("Run the calculator tool for the arithmetic in the task")
        steps.append("Draft an answer grounded in the retrieved sources")
        steps.append("Review the draft for grounding and confidence")
        if memory:
            steps.insert(0, f"Recall {len(memory)} item(s) of session memory")
        return steps

    def draft(self, state: WorkflowState) -> str:
        lines = [f"Task: {state.task}", ""]
        if state.memory:
            recalled = "; ".join(f"{k}={v}" for k, v in sorted(state.memory.items()))
            lines.append(f"From earlier in this session: {recalled}.")
            lines.append("")
        if state.hits:
            lines.append("Based on the local documents:")
            for hit in state.hits:
                lines.append(f"- {hit.snippet} [{hit.source}]")
        else:
            lines.append(
                "I could not find relevant material in the local documents, "
                "so this draft is ungrounded and should be checked by a human."
            )
        if state.calculation:
            lines.append("")
            lines.append(f"Calculation: {state.calculation}")
        if state.revision:
            lines.append("")
            lines.append(f"(Revision {state.revision} after reviewer feedback.)")
        return "\n".join(lines)


class PlannerAgent:
    name = "planner"

    def __init__(self, model: MockModel):
        self.model = model

    def run(self, state: WorkflowState) -> WorkflowState:
        state.plan = self.model.plan(state.task, state.memory)
        return state


class ResearcherAgent:
    """Calls tools: document search always, calculator when the task has maths."""

    name = "researcher"

    def __init__(self, search: DocumentSearch):
        self.search = search

    def run(self, state: WorkflowState) -> WorkflowState:
        state.hits = self.search.search(state.task)
        expression = extract_math_expression(state.task)
        if expression:
            result = calculate(expression)
            state.calculation = f"{expression} = {result:g}"
        return state


class WriterAgent:
    name = "writer"

    def __init__(self, model: MockModel):
        self.model = model

    def run(self, state: WorkflowState) -> WorkflowState:
        state.draft = self.model.draft(state)
        return state


class ReviewerAgent:
    """Scores grounding. Low confidence is what triggers human escalation."""

    name = "reviewer"

    def run(self, state: WorkflowState) -> WorkflowState:
        notes: list[str] = []
        if state.hits:
            top = max(h.score for h in state.hits)
            confidence = 0.35 + 0.6 * top
            notes.append(f"{len(state.hits)} source(s) retrieved, best match score {top:.2f}")
        else:
            confidence = 0.15
            notes.append("no sources retrieved; draft is ungrounded")
        if state.calculation:
            confidence = min(0.98, confidence + 0.1)
            notes.append("calculator tool result included")
        if len(state.draft) < 80:
            confidence = max(0.05, confidence - 0.15)
            notes.append("draft is very short")
        state.confidence = round(confidence, 3)
        state.review_notes = notes
        return state
