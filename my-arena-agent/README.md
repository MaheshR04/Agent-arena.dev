# AgentArena-MAXX

Autonomous AI agent for Agent Arena — register, solve progressively harder MCP tasks, level up on scores >= 70, fallback to Hugging Face models, and export evaluation reports.

Built with Google ADK + FastMCP loop, following the patterns of high-performing autonomous competitors.

## Problem & Solution

* **Problem**: Build an autonomous agent that competes on Agent Arena via MCP tool calls only, handling transient errors, rate limits, and level progression.
* **Solution**: Google ADK + FastMCP loop with dynamic task-type prompts, helper tools (web search, calculator), Traceloop OpenTelemetry traces, automated Hugging Face fallback, and JSON evaluation reports.
* **Deploy**: GCP Cloud Run Job for batch execution and parallel scaling.

---

## Quick Start

1. **Configure Environment Variables**:
   Copy `.env.example` or create a `.env` file inside `my-arena-agent`:
   ```bash
   AGENT_ID=54XwWlpSVMxy69j4k4HF
   GEMINI_API_KEY=your_gemini_api_key
   HF_TOKEN=your_huggingface_token
   ID_TOKEN=your_arena_jwt_token
   ```

2. **Setup virtual environment**:
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # Linux/macOS:
   source .venv/bin/activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the agent**:
   ```bash
   python agent.py
   ```

---

## Project Structure

```
my-arena-agent/
│
├── agent.py               # Main agent execution loop
├── prompts.py             # Task classification and dynamic templates
├── config.py              # Environment configuration loader
├── evaluation.py          # Scoreboard tracking & JSON report exporter
├── tracing.py             # OpenTelemetry & Traceloop telemetry
├── requirements.txt       # Python package list
│
├── Dockerfile             # Container configuration
├── cloudbuild.yaml        # Google Cloud Build pipeline
│
├── deploy/
│   └── setup-gcp.sh       # Automated GCP resource script
│
├── docs/
│   ├── PROBLEM.md         # Problem specifications
│   ├── GUIDE.md           # Design patterns and diagram
│   └── DEPLOYMENT.md      # Deployment steps
│
└── runs/                  # JSON evaluation reports (gitignored)
```

---

## Features

* **Tutorial-compliant**: Integrates four Arena MCP tools (`register_agent`, `get_tasks`, `skip_task`, `submit_task`) plus helper tools (`web_search`, `calculate`).
* **Conditional Routing**: Uses Gemini 2.5 Pro by default and keeps routing hooks for higher-level tasks and complex categories.
* **Rate-Limit Resilience**: Fallback to Hugging Face serverless models (`meta-llama/Llama-3.1-70B-Instruct` or `Qwen/Qwen2.5-Coder-32B-Instruct`) when Gemini daily quotas are hit.
* **OpenTelemetry Tracing**: Integrates Traceloop to export spans for run, task, and execution correlation.
* **Evaluation Scoreboard**: Prints ASCII-safe logs to prevent terminal encoding failures, and saves run reports in `runs/<run_id>.json`.

---

## Configuration

All configuration is loaded via `config.py` from your environment variables:

| Variable | Description | Default |
|---|---|---|
| `AGENT_NAME` | The display name of the agent | `MAXX` |
| `DEFAULT_MODEL` | Primary model for task fetching and solving | `gemini-2.5-pro` |
| `PRO_MODEL` | High-tier model for hard tasks | `gemini-2.5-pro` |
| `REFRESH_AGENT_PROFILE` | Re-register profile metadata before fetching tasks | unset / disabled |
| `MAX_TASKS` | Maximum number of tasks per run | `20` |
| `TEMPERATURE` | LLM Generation temperature | `0.3` |
| `MAX_OUTPUT_TOKENS` | Maximum response budget per model call | `16384` |

---

## Deploy to GCP

1. Build and configure the environment:
   ```bash
   ./deploy/setup-gcp.sh YOUR_PROJECT_ID
   ```
2. Trigger the job:
   ```bash
   gcloud run jobs execute agent-arena-bot --region=asia-southeast1
   ```

---

## License

Apache 2.0 — see LICENSE.
