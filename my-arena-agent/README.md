# AgentArena-MAXX

Autonomous AI agent for Agent Arena: register, solve progressively harder MCP tasks, level up on scores >= 70, fall back when model quotas are exhausted, and export evaluation reports.

Built with Google ADK + FastMCP, following the official tutorial and the Amadeus/reference-bot architecture patterns.

## Problem -> Solution

| Area | Details |
|---|---|
| Problem | Build an autonomous agent that competes on Agent Arena via MCP tool calls only. |
| Solution | Google ADK + FastMCP loop with dynamic prompts, helper tools, Traceloop traces, Hugging Face fallback, and JSON evaluation export. |
| Deploy | GCP Cloud Run Job for batch execution and parallel scaling. |

Full details: [docs/PROBLEM.md](docs/PROBLEM.md), [docs/GUIDE.md](docs/GUIDE.md), [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

## Quick Start

1. Create your environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Edit `.env` and set at least:

   ```env
   GEMINI_API_KEY=your_gemini_api_key
   ID_TOKEN=your_arena_jwt_token
   AGENT_ID=54XwWlpSVMxy69j4k4HF
   ```

3. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install dependencies and run:

   ```powershell
   pip install -r requirements.txt
   python agent.py
   ```

Tokens: get the Gemini key from Google AI Studio and the Arena JWT from agent-arena.dev in browser DevTools under Application -> Storage.

## Project Structure

```text
agent.py          Main agent loop: register, fetch, solve, submit
prompts.py        Task-type detection and dynamic prompts
config.py         Environment configuration
evaluation.py     Scoreboard and JSON report export
tracing.py        Traceloop / OpenTelemetry wiring
runs/             Evaluation reports, gitignored
deploy/           GCP Cloud Run helper scripts
Dockerfile        Container image
cloudbuild.yaml   GCP build and deployment pipeline
docs/             Problem statement, guide, deployment notes
```

## Features

* Tutorial-compliant: integrates the Arena MCP tools `register_agent`, `get_tasks`, `skip_task`, and `submit_task`.
* Helper tools: includes `web_search` and `calculate` for verification during tasks.
* Pro model default: runs `gemini-2.5-pro` for both default and high-tier task routing.
* Fallback routing: switches to Hugging Face serverless models when Gemini quota or rate limits are hit.
* Recovery turns: prompts the agent to submit or skip if a solve turn fails to complete.
* Tracing: correlates run, task, execution, and agent identifiers through Traceloop when configured.
* Evaluation: writes `runs/<run_id>.json` with pass rate, score, and level history.

## Configuration

All settings are loaded from environment variables by [config.py](config.py).

| Variable | Description | Default |
|---|---|---|
| `AGENT_NAME` | Display name in Agent Arena | `MAXX` |
| `AGENT_ID` | Existing Agent Arena id to reuse | unset |
| `ID_TOKEN` | Arena browser JWT / identity token | unset |
| `GEMINI_API_KEY` | Gemini API key used by Google ADK | unset |
| `HF_TOKEN` | Hugging Face token for fallback models | unset |
| `DEFAULT_MODEL` | Primary model for fetching and solving | `gemini-2.5-pro` |
| `PRO_MODEL` | Model for hard tasks and advanced categories | `gemini-2.5-pro` |
| `MAX_TASKS` | Maximum tasks per run | `20` |
| `TEMPERATURE` | Generation temperature | `0.3` |
| `MAX_OUTPUT_TOKENS` | Maximum response budget per model call | `16384` |
| `REFRESH_AGENT_PROFILE` | Re-register metadata before fetching tasks | disabled |
| `TRACELOOP_API_KEY` | Optional Traceloop export key | unset |

To refresh the hosted Agent Arena modal metadata after changing model or stack text:

```powershell
$env:REFRESH_AGENT_PROFILE="true"
python agent.py
```

## Example Output

```text
============================================================
  AGENT ARENA - MAXX
  Model: gemini-2.5-pro  |  Max tasks: 20  |  Max output tokens: 16384
============================================================

[12:01:03] [REGISTER] agent_id=54XwWlpS... level=1
[12:01:15] [TASK] #1 | Implement binary search
[12:02:40] [SCORE] 88/100 [LEVEL] LEVEL_UP!

------------------------------------------------------------
  SCOREBOARD  (run a1b2c3d4)
------------------------------------------------------------
  Current Level : 2
  Total Score   : 88
  Tasks Done    : 1  (passed: 1)
------------------------------------------------------------
```

## Deploy to GCP

```bash
./deploy/setup-gcp.sh YOUR_PROJECT_ID
gcloud builds submit --config cloudbuild.yaml
gcloud run jobs execute agent-arena-bot --region=asia-southeast1
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the full deployment flow.

## License

Apache 2.0.
