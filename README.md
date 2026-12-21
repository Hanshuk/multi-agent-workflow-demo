# Multi-Agent Workflow Demo

A personal demo (December 2026) of a supervised multi-agent workflow:
agents that plan, call tools, remember context, and hand off to a human when
they are unsure.

> **Honest status:** this is a personal learning/demo project, not a
> production system. The "model" is a deterministic mock (extractive,
> rule-based) — there is no LLM call, no API key, and no measured quality
> claim. Documents are three small sample files. The value is the workflow
> architecture: supervision, tool calls, memory, confidence routing, human
> escalation, retries, and an audit trail.

## What it does

A task flows through four agents under a supervisor state machine:

```
RECEIVED -> PLANNING -> RESEARCHING -> DRAFTING -> REVIEWING
                                                    |          |
                                        confidence >= 0.65   confidence < 0.65
                                                    |          |
                                                COMPLETED   ESCALATED -> human
                                                              approve / reject
```

- **Planner** — breaks the task into steps (including recalling session memory).
- **Researcher** — calls tools: keyword search over local documents in
  `data/docs/`, and a safe AST-based calculator when the task contains maths.
- **Writer** — drafts an answer grounded in the retrieved snippets, with
  source citations.
- **Reviewer** — scores confidence from retrieval quality. Below the
  threshold, the supervisor allows one revision pass if sources exist,
  otherwise the run is **escalated to a human approval queue** instead of
  being sent out ungrounded.
- **Supervisor** — owns the state machine, retries flaky tool calls
  (2 retries, every attempt audit-logged), routes on confidence, and records
  every handoff in SQLite.

State lives in SQLite: `runs`, `audit_log` (every transition, tool call,
retry, and human decision), `memory` (per-session context recalled on
follow-up tasks), and `approvals` (the human queue).

## Architecture note: LangGraph-style, standard-library implementation

The design follows the LangGraph pattern — named nodes, shared typed state,
conditional edges — but is implemented directly with the Python standard
library so it runs anywhere with zero installs. Mapping if you port it:

| This demo | LangGraph equivalent |
| --- | --- |
| `WorkflowState` dataclass | graph state schema |
| Planner/Researcher/Writer/Reviewer `run(state)` | nodes |
| `Supervisor._transition` + audit log | edges + checkpointer |
| confidence routing / revision loop | conditional edges |
| approval queue + `decide()` | `interrupt()` human-in-the-loop |
| SQLite `memory` table | long-term store |
| `MockModel` | LLM client (OpenAI/Anthropic/Ollama) |

A production version would additionally use PostgreSQL + a vector store for
memory, Redis/Celery (or similar) for queued execution, real LLM providers
behind `MockModel`'s interface, and auth on the web layer. None of that is
in this demo, deliberately.

## Run it

Requires Python 3.11+. No dependencies.

```bash
# CLI: a grounded task completes on its own
python -m app run "How should membership billing handle payment webhooks? What is 1200 / 12?"

# CLI: an ungrounded task escalates to the human queue
python -m app run "Explain quantum chromodynamics"
python -m app approvals
python -m app approve 1        # or: python -m app reject 1

python -m app list             # recent runs

# Web UI + JSON API
python -m app serve            # http://127.0.0.1:8000
```

The database defaults to `workflow.db` (override with `--db` or
`WORKFLOW_DB`). Session memory: pass `--session <id>` to `run` and follow-up
tasks recall the previous task/draft.

Try editing the sample documents in `data/docs/` or adding your own `.md`
files — the researcher searches whatever is there.

## Docker

```bash
docker compose up --build      # web UI on http://127.0.0.1:8000
# or
docker build -t multi-agent-workflow-demo .
docker run --rm -p 8000:8000 multi-agent-workflow-demo
```

## Tests

```bash
python -m unittest discover -v
```

15 tests cover the calculator (including rejecting code injection),
document search, the happy path with audit trail, calculator tool use,
low-confidence escalation, human approve/reject (including double-decide),
flaky-tool retry, persistent-failure handling, session memory recall,
SQLite persistence, and the web UI/JSON API.

## Layout

```
app/
  agents.py    planner / researcher / writer / reviewer + MockModel
  workflow.py  supervisor state machine, retries, confidence routing
  tools.py     document search + safe calculator
  store.py     SQLite runs / audit / memory / approvals
  server.py    stdlib web UI + JSON API
  cli.py       run / list / approvals / approve / reject / serve
data/docs/     sample documents the researcher searches
tests/         unittest suite
```

## Limitations

- Mock model: drafts are extractive snippets, not generated prose. Confidence
  is a retrieval heuristic, not a calibrated probability.
- Keyword search only — no embeddings, no reranking.
- Single-process SQLite; the web UI has no authentication. Do not expose it
  publicly as-is.
- No streaming, no parallel agent execution, no real provider failover.
