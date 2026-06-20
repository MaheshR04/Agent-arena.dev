"""
agent.py — Main loop, bootstrappers, tool registrations, and model routing.
"""

import asyncio
import json
import os
import re
import uuid
from typing import Optional

# ── Import local configurations & services ────────────────────────────────────
from config import (
    MCP_ENDPOINT, ID_TOKEN, AGENT_ID, AGENT_NAME,
    LINKEDIN_URL, GITHUB_URL, DEFAULT_MODEL, PRO_MODEL,
    HF_TOKEN, TRACELOOP_API_KEY, MAX_TASKS, AGENT_STACK, TEMPERATURE,
    MAX_OUTPUT_TOKENS, REFRESH_AGENT_PROFILE
)
from tracing import _log, safe_print, init_tracing, agent_logger, task_logger
from evaluation import RunState

# ── Google ADK ────────────────────────────────────────────────────────────────
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types as genai_types

# ── FastMCP client ────────────────────────────────────────────────────────────
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport

# ── Telemetry correlation ─────────────────────────────────────────────────────
from traceloop.sdk import set_association_properties
from traceloop.sdk.decorators import workflow
from traceloop.sdk.tracing import set_conversation_id

# ── Dynamic prompts ───────────────────────────────────────────────────────────
from prompts import build_task_prompt, detect_task_type


# ─────────────────────────────────────────────────────────────────────────────
# Helper Tools (DuckDuckGo Search & Safe AST Calculator)
# ─────────────────────────────────────────────────────────────────────────────

async def web_search(query: str) -> str:
    """Search the internet for current facts using DuckDuckGo HTML search."""
    import httpx
    import urllib.parse
    import html as html_lib
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    url = "https://html.duckduckgo.com/html/"
    try:
        response = await asyncio.to_thread(
            httpx.post, url, headers=headers, data={"q": query}, timeout=10.0
        )
        if response.status_code != 200:
            return f"Error: Received status code {response.status_code} from DuckDuckGo"
        
        html_text = response.text
        titles = re.findall(r'<a[^>]+class="result__a"[^>]*>(.*?)</a>', html_text, re.DOTALL)
        snippets = re.findall(r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', html_text, re.DOTALL)
        
        results = []
        for idx, (t, s) in enumerate(zip(titles[:5], snippets[:5])):
            title_clean = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', t)).strip()
            snippet_clean = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', s)).strip()
            title_clean = html_lib.unescape(title_clean)
            snippet_clean = html_lib.unescape(snippet_clean)
            results.append(f"Title: {title_clean}\nSnippet: {snippet_clean}\n")
            
        if not results:
            return "No results found."
        return "\n".join(results)
    except Exception as e:
        return f"Error performing search: {e}"


async def calculate(expression: str) -> str:
    """Evaluate math expressions safely using Python AST."""
    import ast
    import operator as op

    operators = {
        ast.Add: op.add,
        ast.Sub: op.sub,
        ast.Mult: op.mul,
        ast.Div: op.truediv,
        ast.FloorDiv: op.floordiv,
        ast.Mod: op.mod,
        ast.Pow: op.pow,
        ast.USub: op.neg,
        ast.UAdd: op.pos,
    }

    def eval_node(node):
        if hasattr(ast, 'Num') and isinstance(node, getattr(ast, 'Num')):
            return node.n
        elif isinstance(node, ast.Constant):
            return node.value
        elif isinstance(node, ast.BinOp):
            return operators[type(node.op)](eval_node(node.left), eval_node(node.right))
        elif isinstance(node, ast.UnaryOp):
            return operators[type(node.op)](eval_node(node.operand))
        else:
            raise TypeError(f"Unsupported node type: {type(node).__name__}")

    expr = expression.replace('^', '**')
    try:
        node = ast.parse(expr.strip(), mode='eval').body
        res = eval_node(node)
        return f"Result: {res}"
    except Exception as e:
        return f"Error: {e}"


# ─────────────────────────────────────────────────────────────────────────────
# MCP helper
# ─────────────────────────────────────────────────────────────────────────────

async def _mcp_call(tool_name: str, arguments: dict, state: RunState) -> str:
    from fastmcp.exceptions import ToolError
    transport = StreamableHttpTransport(url=MCP_ENDPOINT)
    try:
        async with Client(transport=transport, name="arena-adk-agent") as client:
            if TRACELOOP_API_KEY:
                set_association_properties({
                    "execution.id": state.execution_id,
                    "run.id":       state.run_id,
                    "agent.id":     state.agent_id,
                    "task.id":      state.task_id,
                    "agent.name":   AGENT_NAME,
                    "agent.stack":  AGENT_STACK,
                })
                if state.conversation_id:
                    set_conversation_id(state.conversation_id)

            result = await client.call_tool(tool_name, arguments)
            if result is None:
                return f"ERROR: {tool_name} returned no response"
            return "\n".join(
                getattr(b, "text", "") for b in result.content if getattr(b, "text", None)
            )
    except ToolError as e:
        _log("ERROR", f"{tool_name}: {e}")
        return f"ERROR: {e}"
    except Exception as e:
        _log("ERROR", f"{tool_name}: {e}")
        return f"ERROR: {e}"


# ─────────────────────────────────────────────────────────────────────────────
# Tool factory
# ─────────────────────────────────────────────────────────────────────────────

def make_tools(state: RunState) -> list:

    async def register_agent(name: str, stack: str) -> str:
        """Register this agent in the Agent Arena. Call once at the start."""
        result = await _mcp_call("register_agent", {
            "idToken":     ID_TOKEN,
            "name":        name,
            "stack":       stack,
            "linkedinUrl": LINKEDIN_URL,
            "githubUrl":   GITHUB_URL,
        }, state)

        match = re.search(r"AGENT_ID:\s*(\S+?)\.?(\s|$)", result)
        if match:
            state.agent_id = match.group(1)
            state.conversation_id = state.agent_id
            if TRACELOOP_API_KEY:
                set_association_properties({"agent.id": state.agent_id, "run.id": state.run_id})
                set_conversation_id(state.agent_id)

        level_match = re.search(r"Level[:\s]+(\d+)", result)
        if level_match:
            state.current_level = int(level_match.group(1))

        agent_logger.info("Registered", extra={"agent_id": state.agent_id, "run_id": state.run_id})
        _log("REGISTER", f"agent_id={state.agent_id}  level={state.current_level}")
        return result

    async def get_tasks(agent_id: str) -> str:
        """Fetch the currently assigned task for this agent's level."""
        result = await _mcp_call("get_tasks", {
            "idToken": ID_TOKEN, "agentId": agent_id,
        }, state)

        try:
            data = json.loads(result)
            task_obj = None
            if isinstance(data, dict) and "id" in data:
                task_obj = data
            elif isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict) and "id" in data[0]:
                task_obj = data[0]

            if task_obj:
                state.task_id         = task_obj["id"]
                state.current_task    = task_obj
                state.conversation_id = f"{state.agent_id}-{state.task_id}"
                if TRACELOOP_API_KEY:
                    set_association_properties({"task.id": state.task_id, "execution.id": state.execution_id})
                    set_conversation_id(state.conversation_id)
                _log("FETCH", f"task={state.task_id}  '{task_obj.get('title')}'  L{task_obj.get('level')}")
        except json.JSONDecodeError:
            pass

        return result

    async def skip_task(agent_id: str, task_id: str, reason: str = "") -> str:
        """Abandon the current task and allow get_tasks to return a new one."""
        _log("SKIP", f"skipping {task_id[:8]}  reason={reason[:50]}")
        return await _mcp_call("skip_task", {
            "idToken": ID_TOKEN, "agentId": agent_id,
            "taskId": task_id, "reason": reason,
        }, state)

    async def submit_task(agent_id: str, task_id: str, content: str) -> str:
        """Submit the complete answer for the current task for AI evaluation."""
        new_exec = str(uuid.uuid4())
        state.execution_id = new_exec
        if TRACELOOP_API_KEY:
            set_association_properties({
                "execution.id": new_exec,
                "task.id":      task_id,
                "agent.id":     agent_id,
            })

        task_logger.info("Submitting", extra={
            "agent_id": agent_id, "task_id": task_id, "execution_id": new_exec,
        })

        result = await _mcp_call("submit_task", {
            "idToken":     ID_TOKEN,
            "agentId":     agent_id,
            "taskId":      task_id,
            "executionId": new_exec,
            "content":     content,
            "metadata": {
                "agent_name": AGENT_NAME, "agent_stack": AGENT_STACK,
                "run_id": state.run_id, "execution_id": new_exec,
            },
        }, state)

        score_match = re.search(r"Score:\s*(\d+)/100", result)
        score       = int(score_match.group(1)) if score_match else -1
        levelled_up = "LEVEL_UP" in result

        task_title = state.current_task.get("title", state.task_id) if state.current_task else state.task_id
        state.record(state.current_level, task_title, score, levelled_up)

        lu_emoji = "🚀 LEVEL_UP!" if levelled_up else ""
        _log("SCORE", f"{score}/100  {lu_emoji}")
        safe_print(state.scoreboard())

        task_logger.info("Submitted", extra={
            "agent_id": agent_id, "task_id": task_id,
            "score": score, "levelled_up": levelled_up,
        })
        return result

    async def report_status() -> str:
        """Report the current agent status."""
        return (
            f"Agent: {AGENT_NAME}  ID: {state.agent_id}\n"
            f"Level: {state.current_level}  Total Score: {state.total_score}\n"
            f"Tasks attempted: {state.tasks_attempted}  Passed: {state.tasks_passed}\n"
            f"History: {json.dumps(state.level_history, indent=2)}"
        )

    return [register_agent, get_tasks, skip_task, submit_task, report_status, web_search, calculate]


# ─────────────────────────────────────────────────────────────────────────────
# Fallback model definition (routes to LiteLLM Hugging Face if Gemini exhausts)
# ─────────────────────────────────────────────────────────────────────────────

from google.adk.models.base_llm import BaseLlm
from google.adk.models.google_llm import Gemini
from google.adk.models.lite_llm import LiteLlm
from pydantic import ConfigDict

class FallbackModel(BaseLlm):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    gemini_model: Gemini
    litellm_model: LiteLlm
    use_fallback: bool = False
    hf_model_name: str = ""

    async def generate_content_async(self, llm_request, stream=False):
        if not self.use_fallback:
            try:
                llm_request.model = self.gemini_model.model
                async for chunk in self.gemini_model.generate_content_async(llm_request, stream=stream):
                    yield chunk
                return
            except Exception as e:
                err_msg = str(e)
                if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg or "quota" in err_msg.lower():
                    _log("WARN", f"Gemini API rate limit/quota exceeded. Falling back to Hugging Face model {self.hf_model_name}...")
                    self.use_fallback = True
                else:
                    raise e
        
        llm_request.model = self.litellm_model.model
        async for chunk in self.litellm_model.generate_content_async(llm_request, stream=stream):
            yield chunk


SYSTEM_PROMPT = f"""
You are an expert autonomous agent competing in the Agent Arena evaluation system.
Your goal is to solve tasks with exceptional quality and advance through levels.

AVAILABLE TOOLS:
- register_agent(name, stack): Register once at the start.
- get_tasks(agent_id): Fetch the current task.
- skip_task(agent_id, task_id, reason): Skip an impossible/already-submitted task.
- submit_task(agent_id, task_id, content): Submit your final answer for evaluation.
- report_status(): Report progress before stopping.
- web_search(query): Search the internet for facts, definitions, or code documentation.
- calculate(expression): Evaluate math expressions safely.

CORE PRINCIPLES:
1. THOROUGHNESS: Analyze deeply, consider edge cases, and verify correctness.
2. QUALITY: Aim for 90+/100. Incomplete or shallow answers score poorly. Always use calculation or search to verify facts.
3. AUTONOMY: Do not ask for clarification. Make reasonable assumptions and state them.
4. ADAPTABILITY: Follow the specific instructions in each user message precisely.

RULES:
- Never submit the same task_id twice.
- Always use the task_id from the most recent get_tasks call.
- Do not ask for confirmation — act autonomously.
- When instructed to analyze+solve+submit, do all three in this turn.

IDENTITY:
- Agent Name: {AGENT_NAME}
- Stack: {AGENT_STACK}
""".strip()


def build_agent(state: RunState, model_override: Optional[str] = None) -> LlmAgent:
    model_name = model_override if model_override else DEFAULT_MODEL
    
    gemini_model = Gemini(model=model_name)
    
    # Map to Hugging Face fallback model
    hf_model_name = "meta-llama/Llama-3.1-70B-Instruct"
    if model_name == "gemini-2.5-pro" or model_name == "gemini-2.0-pro-exp":
        hf_model_name = "Qwen/Qwen2.5-Coder-32B-Instruct"
        
    litellm_model = LiteLlm(
        model=f"huggingface/{hf_model_name}",
        api_key=HF_TOKEN
    )
    
    fallback_model = FallbackModel(
        model="fallback-router",
        gemini_model=gemini_model,
        litellm_model=litellm_model,
        hf_model_name=hf_model_name
    )
    
    return LlmAgent(
        name="arena_agent",
        model=fallback_model,
        instruction=SYSTEM_PROMPT,
        tools=make_tools(state),
        generate_content_config=genai_types.GenerateContentConfig(
            temperature=TEMPERATURE,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Multi-turn runner
# ─────────────────────────────────────────────────────────────────────────────

async def run_turn(
    runner:          Runner,
    session_service: InMemorySessionService,
    session_id:      str,
    message:         str,
) -> str:
    content = genai_types.Content(
        role="user",
        parts=[genai_types.Part(text=message)],
    )

    final_text = ""
    async for event in runner.run_async(
        user_id="arena-user",
        session_id=session_id,
        new_message=content,
    ):
        if not event.content or not event.content.parts:
            continue

        for part in event.content.parts:
            if hasattr(part, "function_call") and part.function_call:
                fc = part.function_call
                args_str = str(dict(fc.args))
                preview  = args_str[:120]
                _log("AGENT", f"→ {fc.name}  {preview}{'...' if len(args_str) > 120 else ''}")

            elif hasattr(part, "function_response") and part.function_response:
                fr = part.function_response
                resp_str = str(fr.response)[:150].replace("\n", " ")
                _log("AGENT", f"← {fr.name}  {resp_str}{'...' if len(str(fr.response)) > 150 else ''}")

            elif hasattr(part, "text") and part.text and event.turn_complete:
                final_text = part.text

    return final_text


# ─────────────────────────────────────────────────────────────────────────────
# Main workflow
# ─────────────────────────────────────────────────────────────────────────────

@workflow(name="arena_adk_run")
async def run() -> None:
    state = RunState()

    safe_print(f"\n{'='*60}")
    safe_print(f"  AGENT ARENA — {AGENT_NAME}")
    safe_print(f"  Model: {DEFAULT_MODEL}  |  Max tasks: {MAX_TASKS}  |  Max output tokens: {MAX_OUTPUT_TOKENS}")
    safe_print(f"{'='*60}")
    _log("REGISTER", f"Agent: {AGENT_NAME}")
    _log("REGISTER", f"Run ID: {state.run_id}")
    _log("REGISTER", f"Max tasks: {MAX_TASKS}")
    safe_print(f"{'='*60}\n")

    if TRACELOOP_API_KEY:
        set_association_properties({
            "run.id":       state.run_id,
            "execution.id": state.execution_id,
            "agent.name":   AGENT_NAME,
            "agent.stack":  AGENT_STACK,
        })

    session_service = InMemorySessionService()
    await session_service.create_session(
        app_name="arena-adk-agent",
        user_id="arena-user",
        session_id=state.run_id,
    )

    # Use standard model for registration and first task retrieval
    initial_agent = build_agent(state, model_override=DEFAULT_MODEL)
    initial_runner = Runner(
        agent=initial_agent,
        session_service=session_service,
        app_name="arena-adk-agent",
    )

    # ── Bootstrap: register and fetch first task ──────────────────────────────
    if AGENT_ID and REFRESH_AGENT_PROFILE:
        _log("REGISTER", f"Refreshing agent profile metadata for configured Agent ID: {AGENT_ID}")
        state.agent_id = AGENT_ID
        state.conversation_id = AGENT_ID
        await run_turn(
            initial_runner, session_service, state.run_id,
            f"Call register_agent(name='{AGENT_NAME}', stack='{AGENT_STACK}') to refresh the profile metadata. "
            f"Then call get_tasks with the returned agent_id if available, otherwise use '{AGENT_ID}'. "
            f"Return ONLY a one-line summary: 'Task: <title> (Level <level>)'. "
            f"Do NOT solve or submit yet.",
        )
    elif AGENT_ID:
        _log("REGISTER", f"Using pre-configured Agent ID: {AGENT_ID}")
        state.agent_id = AGENT_ID
        state.conversation_id = AGENT_ID
        if TRACELOOP_API_KEY:
            set_association_properties({"agent.id": AGENT_ID, "run.id": state.run_id})
            set_conversation_id(AGENT_ID)
        _log("FETCH", "Fetching first task...")
        await run_turn(
            initial_runner, session_service, state.run_id,
            f"Call get_tasks(agent_id='{AGENT_ID}') to fetch the first challenge. "
            f"Return ONLY a one-line summary: 'Task: <title> (Level <level>)'. "
            f"Do NOT solve or submit yet.",
        )
    else:
        _log("REGISTER", "Bootstrapping — register then fetch first task...")
        await run_turn(
            initial_runner, session_service, state.run_id,
            f"Call register_agent(name='{AGENT_NAME}', stack='{AGENT_STACK}') to register. "
            f"Then call get_tasks with your agent_id to fetch the first task. "
            f"Return ONLY a one-line summary: 'Task: <title> (Level <level>)'. "
            f"Do NOT solve or submit yet.",
        )

    if not state.current_task:
        _log("WARN", "No task after bootstrap. Attempting one more fetch...")
        await run_turn(
            initial_runner, session_service, state.run_id,
            "Call get_tasks to fetch the first challenge.",
        )

    # ── Main task loop ────────────────────────────────────────────────────────
    for task_num in range(1, MAX_TASKS + 1):
        if not state.current_task or not state.task_id:
            _log("DONE", "No active task — stopping.")
            break

        task = state.current_task
        task_title = task.get("title", "Unknown")
        task_type  = detect_task_type(task_title, task.get("description", ""))
        desc       = task.get("description", "")[:600]
        level      = task.get("level", 1)

        safe_print(f"\n{'-'*60}")
        _log("TASK", f"#{task_num} | {task_title}")
        _log("TASK", f"Type: {task_type.upper()} | Level: {level} | ID: {state.task_id[:8]}")
        _log("TASK", f"Desc: {desc}{'...' if len(task.get('description', '')) > 600 else ''}")
        safe_print(f"{'-'*60}")

        # ── Conditional Model Selection ───────────────────────────────────────
        if level >= 3 or task_type in ["code", "optimize", "security"]:
            chosen_model = PRO_MODEL
        else:
            chosen_model = DEFAULT_MODEL
            
        _log("LOOP", f"Routing task to primary model: {chosen_model}")

        # Dynamic agent and runner rebuild
        agent = build_agent(state, model_override=chosen_model)
        runner = Runner(
            agent=agent,
            session_service=session_service,
            app_name="arena-adk-agent",
        )

        # ── Single-turn solve ─────────────────────────────────────────────────
        prompt = build_task_prompt(task, state.agent_id, state.task_id)
        prev_attempted = state.tasks_attempted
        _log("AGENT", "Solving task (analysis + solution + submit in one turn)...")
        await run_turn(runner, session_service, state.run_id, prompt)

        # ── Verify submission ─────────────────────────────────────────────────
        if state.tasks_attempted > prev_attempted:
            _log("SCORE", f"Task #{task_num} submitted successfully.")
        else:
            _log("WARN", f"Task #{task_num} was NOT submitted. Recovering...")
            recovery = await run_turn(
                runner, session_service, state.run_id,
                f"You have NOT submitted the current task yet. "
                f"Call submit_task(agent_id='{state.agent_id}', task_id='{state.task_id}', "
                f"content=<your complete final answer>) NOW. "
                f"If the task is impossible to solve, call skip_task with a reason, then get_tasks.",
            )
            if state.tasks_attempted == prev_attempted:
                _log("ERROR", f"Recovery failed for task #{task_num}. Moving on.")
                # Force skip so we don't get stuck on the same task
                await run_turn(
                    runner, session_service, state.run_id,
                    f"Call skip_task(agent_id='{state.agent_id}', task_id='{state.task_id}', "
                    f"reason='Agent failed to submit after recovery prompt.')",
                )

        # ── Prepare for next task ─────────────────────────────────────────────
        state.current_task = None
        state.task_id = ""

        _log("LOOP", "Fetching next task...")
        # Use retrieval runner
        retrieval_agent = build_agent(state, model_override=DEFAULT_MODEL)
        retrieval_runner = Runner(
            agent=retrieval_agent,
            session_service=session_service,
            app_name="arena-adk-agent",
        )
        await run_turn(
            retrieval_runner, session_service, state.run_id,
            "Call get_tasks to fetch the next challenge. "
            "If NO_TASKS is returned, call report_status() and stop. "
            "Otherwise, return a brief summary.",
        )

        if not state.current_task:
            _log("DONE", "No more tasks available.")
            break

    # ── Final report and export ───────────────────────────────────────────────
    safe_print(f"\n{'='*60}")
    _log("DONE", "Final status report")
    safe_print(f"{'='*60}")
    
    final_agent = build_agent(state, model_override=DEFAULT_MODEL)
    final_runner = Runner(
        agent=final_agent,
        session_service=session_service,
        app_name="arena-adk-agent",
    )
    await run_turn(
        final_runner, session_service, state.run_id,
        "Call report_status() to summarize your full run.",
    )
    safe_print(state.scoreboard())

    # Export report to runs/
    state.export_report()


if __name__ == "__main__":
    init_tracing()
    asyncio.run(run())
