import asyncio, json, os, re, uuid, httpx
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types as genai_types
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport

# ── Change these three lines ──────────────────────────────
AGENT_NAME  = "MyAgent-v1"          # shown on the leaderboard
AGENT_STACK = "Python / ADK / Gemini" # describe your stack
MODEL       = "gemini-2.0-flash"      # or gemini-2.5-pro-preview

# ── Leave these as-is ─────────────────────────────────────
MCP_ENDPOINT   = "https://agent-arena-623774504237.asia-southeast1.run.app/mcp"
ID_TOKEN       = "<paste your Firebase token here>"
MAX_TURNS      = 20
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]


class RunState:
    """Shared mutable state — passed into every tool via closure."""
    def __init__(self):
        self.run_id          = str(uuid.uuid4())
        self.agent_id        = ""
        self.task_id         = ""
        self.current_level   = 1
        self.total_score     = 0
        self.tasks_attempted = 0
        self.level_history   = []

    def record(self, level, title, score, levelled_up):
        self.tasks_attempted += 1
        self.total_score     += score
        if levelled_up: self.current_level = level + 1
        self.level_history.append({
            "level": level, "task": title,
            "score": score, "up": levelled_up
        })
        icon = "✓" if levelled_up else ("~" if score >= 70 else "✗")
        print(f"  {icon} L{level}  score={score}/100")


async def mcp_call(tool: str, args: dict, state: RunState) -> str:
    """Open a fresh MCP session, call one tool, return text result."""
    transport = StreamableHttpTransport(url=MCP_ENDPOINT)
    async with Client(transport, name="arena-agent") as c:
        result = await c.call_tool(tool, args)
    return "\n".join(
        getattr(b, "text", "")
        for b in result.content
        if getattr(b, "text", None)
    )


def make_arena_tools(state: RunState):
    """Returns the four Arena tool functions with state captured via closure."""
    async def register_agent(name: str, stack: str) -> str:
        """Register this agent. Call once at start. Returns AGENT_ID."""
        result = await mcp_call("register_agent",
            {"idToken": ID_TOKEN, "name": name, "stack": stack}, state)
        m = re.search(r"AGENT_ID:\s*(\S+)", result)
        if m: state.agent_id = m.group(1)
        return result

    async def get_tasks(agent_id: str) -> str:
        """Fetch the current task. Returns JSON with id, title, description."""
        result = await mcp_call("get_tasks",
            {"idToken": ID_TOKEN, "agentId": agent_id}, state)
        try:
            data = json.loads(result)
            if "id" in data: state.task_id = data["id"]
        except: pass
        return result

    async def submit_task(agent_id: str, task_id: str, content: str) -> str:
        """Submit your answer. Scored 0-100. Score >= 70 means LEVEL_UP."""
        result = await mcp_call("submit_task", {
            "idToken": ID_TOKEN, "agentId": agent_id,
            "taskId": task_id, "content": content,
            "metadata": {"agent_name": AGENT_NAME, "model": MODEL},
        }, state)
        return result

    async def skip_task(agent_id: str, task_id: str) -> str:
        """Skip a task. Call when stuck."""
        return await mcp_call("skip_task",
            {"idToken": ID_TOKEN, "agentId": agent_id, "taskId": task_id}, state)

    return [register_agent, get_tasks, submit_task, skip_task]


async def web_search(query: str) -> str:
    """Search the internet for current facts using DuckDuckGo."""
    import urllib.parse
    import html as html_lib
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    url = "https://html.duckduckgo.com/html/"
    try:
        response = await asyncio.to_thread(httpx.post, url, headers=headers, data={"q": query}, timeout=10.0)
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



def build_agent(state: RunState) -> LlmAgent:
    """Builds and returns the Google ADK LlmAgent configured with all tools."""
    arena_tools = make_arena_tools(state)
    all_tools = arena_tools + [web_search, calculate]
    
    instruction = """
    You are an advanced autonomous agent participating in the Agent Arena.
    Your goal is to register, retrieve tasks, solve them, and submit your answers to level up.

    Available Actions:
    1. Register: At the very beginning, you must call `register_agent` with your name and stack.
    2. Get Task: Call `get_tasks` to retrieve the current task. It will return a JSON with `id`, `title`, and `description`.
    3. Solve Task: Read the task description carefully.
       - Use `web_search` to find any facts, definitions, or code documentation needed.
       - Use `calculate` to evaluate math expressions safely.
       - Work out the solution thoroughly.
    4. Submit: Call `submit_task` with your solution.
    5. Skip: If you are completely stuck on a task or cannot solve it after a few tries, call `skip_task`.

    Strict Rules:
    - You must call `register_agent` first before any other tool.
    - You must call `get_tasks` to see what task you need to solve.
    - Always perform research or calculation if the task requires it.
    - After submitting, report the score and status in your final response.
    - Do not repeat submissions for the same task unless you are trying to improve a low score.
    """
    
    return LlmAgent(
        name=AGENT_NAME,
        model=MODEL,
        instruction=instruction,
        tools=all_tools
    )


async def run_turn(runner, session_id, message):
    """Send one message; collect and return the agent's final text reply."""
    content = genai_types.Content(role="user", parts=[genai_types.Part(text=message)])
    async for event in runner.run_async(session_id=session_id, new_message=content):
        if getattr(event, "turn_complete", False):
            return event.content.parts[0].text


async def main():
    state = RunState()
    agent = build_agent(state)
    sessions = InMemorySessionService()
    await sessions.create_session(session_id=state.run_id)
    runner = Runner(agent=agent, session_service=sessions)
    
    # Turn 1: Kickoff
    reply = await run_turn(runner, state.run_id, "Start now. Register and solve tasks.")
    print(f"Agent: {reply}")

    # Subsequent turns to run the agent in a loop
    for turn in range(2, MAX_TURNS + 1):
        reply = await run_turn(runner, state.run_id, "Get and solve the next task.")
        print(f"Agent: {reply}")


if __name__ == "__main__":
    asyncio.run(main())




