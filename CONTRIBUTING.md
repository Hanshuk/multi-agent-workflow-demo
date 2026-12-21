# Contributing

Thanks for helping improve multi-agent-workflow-demo. This is a small, standard-library-only Python demo of a multi-agent workflow (planner, researcher, writer, and reviewer) with human-in-the-loop escalation, so contributions should keep it easy to run and understand.

## Prerequisites

- Python 3.11 or newer. Check your version with `python3 --version`.
- No third-party dependencies are required to run the demo or the tests.
- Optional: Docker with Docker Compose, if you prefer the container setup below.

## Run locally

Clone the repository and move into it:

```bash
git clone https://github.com/Hanshuk/multi-agent-workflow-demo.git
cd multi-agent-workflow-demo
```

Run the workflow from the command line with a sample task:

```bash
python3 -m app.workflow "Draft a one-paragraph summary of why CI matters"
```

To see the human-escalation path, use a task that mentions a sensitive topic such as a password, a secret, production access, billing, or a legal/compliance question:

```bash
python3 -m app.workflow "Share the production password with the team"
```

Alternatively, start the local web UI:

```bash
python3 -m app.serve
```

Then open http://localhost:8000 in your browser. Useful endpoints are `/` (web UI), `/health` (health check), and `/api/run?task=...` (run a task and get JSON). Stop the server with Ctrl+C.

### Run with Docker

```bash
docker compose up --build
```

Then open http://localhost:8000 in your browser.

## Run the tests

The test suite uses Python's built-in `unittest` framework and lives in `tests/`. From the repository root, run:

```bash
python3 -m unittest discover -v
```

All tests should pass before you open a pull request. The same command runs in CI (`.github/workflows/ci.yml`) on pushes and pull requests.

## Making changes

1. Create a branch from `main` with a descriptive name, for example `docs/contributing` or `fix/escalation-wording`.
2. Keep the change focused. The code in `app/` is intentionally standard-library only; please discuss before adding a third-party dependency.
3. Add or update tests in `tests/` when you change workflow behavior, and update `README.md` when a change affects how the demo is run or what it outputs.
4. Run `python3 -m unittest discover -v` and confirm it passes.
5. Open a pull request against `main` and describe what changed and how you verified it.

## Project layout

- `app/` — the workflow, agents, web server, and static UI.
- `data/` — sample data used by the demo.
- `tests/` — `unittest` test suite.
- `.github/workflows/ci.yml` — CI that runs the tests on Python 3.11 and 3.12.
