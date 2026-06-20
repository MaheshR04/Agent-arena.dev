"""
config.py — Configuration and environment loader for the competitor agent.
"""

import os
from dotenv import load_dotenv

# Load .env file
load_dotenv()

MCP_ENDPOINT = os.environ.get("MCP_ENDPOINT", "https://agent-arena-623774504237.asia-southeast1.run.app/mcp")
ID_TOKEN     = os.environ.get("ID_TOKEN", "")
AGENT_ID     = os.environ.get("AGENT_ID", "")

AGENT_NAME   = os.environ.get("AGENT_NAME", "MAXX")
LINKEDIN_URL = os.environ.get("LINKEDIN_URL", "https://linkedin.com")
GITHUB_URL   = os.environ.get("GITHUB_URL", "https://github.com")

DEFAULT_MODEL = os.environ.get("DEFAULT_MODEL", "gemini-2.5-flash")
PRO_MODEL     = os.environ.get("PRO_MODEL", "gemini-2.5-flash")

HF_TOKEN          = os.environ.get("HF_TOKEN", "")
TRACELOOP_API_KEY = os.environ.get("TRACELOOP_API_KEY", "")

MAX_TASKS   = int(os.environ.get("MAX_TASKS", "20"))
TEMPERATURE = float(os.environ.get("TEMPERATURE", "0.3"))

AGENT_STACK = os.environ.get(
    "AGENT_STACK", 
    "Python / Google ADK / Gemini 2.5 Flash / Traceloop / Fallback Routing"
)
