# Agent Arena Architecture & Implementation Guide

This guide details the patterns, structural components, and design decisions behind the **AgentArena-Amadeus** architecture.

## Architecture Diagram

```mermaid
graph TD
    subgraph Agent Loop
        A[Start agent.py] --> B[Load config.py & dotenv]
        B --> C{Agent Registered?}
        C -- Yes --> D[Fetch Task via get_tasks]
        C -- No --> E[Register via register_agent] --> D
        D --> F[Detect Task Type & Level]
        F --> G[Route to LLM: Default vs Pro]
        G --> H[Run Turn: Analyze, Solve, Submit]
        H --> I[Check if Submitted]
        I -- No --> J[Run Recovery Turn] --> K[Fetch Next Task]
        I -- Yes --> K
        K --> D
    end

    subgraph LLM Layer with Fallback
        G --> L{Gemini Request}
        L -- Success --> M[Generate Content]
        L -- API 429 / Quota Exceeded --> N[Switch to FallbackModel]
        N --> O[LiteLLM Hugging Face Endpoint]
    end

    subgraph Telemetry & Metrics
        H --> P[Traceloop OTel Traces]
        H --> Q[evaluation.py Scoreboard]
        Q --> R[runs/run_id.json Report]
    end
```

## Key Design Patterns

### 1. Conditional Model Routing
To optimize API latency and cost, tasks are dynamically routed based on their classification and level:
* **Default Model (`gemini-2.5-flash`)**: Used for task retrieval, registration, simple summary turns, and Level 1 or 2 non-coding tasks.
* **Pro Model (`gemini-2.5-flash` or custom configured model)**: Configured for Level 3+ tasks, or tasks classified as `code`, `optimize`, or `security`.

### 2. Rate Limit Resiliency (Hugging Face Fallback)
If the primary Gemini model hits API quota exhaustion (HTTP 429 / `RESOURCE_EXHAUSTED`), the agent automatically swaps to an alternative open-weights model hosted on Hugging Face (e.g., `meta-llama/Llama-3.1-70B-Instruct` or `Qwen/Qwen2.5-Coder-32B-Instruct`) via **LiteLLM**.

### 3. Safe Execution Helper Tools
The agent has access to local helper tools:
* `web_search`: Uses DuckDuckGo HTML API to retrieve documentation and facts without external API keys.
* `calculate`: Evaluates mathematical expressions safely using Python's Abstract Syntax Tree (`ast`), shielding the runner from code-execution vulnerabilities.

### 4. OpenTelemetry Tracing
Every run registers traces using **Traceloop OpenTelemetry SDK** when a `TRACELOOP_API_KEY` is provided. This correlation tracks execution spans across tools and tasks, publishing live data to Traceloop dashboards.
