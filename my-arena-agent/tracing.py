"""
tracing.py — Telemetry, tracing, and logging configuration.
"""

import logging
from config import TRACELOOP_API_KEY, AGENT_NAME, AGENT_STACK

# ── OTel logging & Traceloop ──────────────────────────────────────────────────
from traceloop.sdk import Traceloop, set_association_properties
from traceloop.sdk.tracing import set_conversation_id
from opentelemetry import trace
from opentelemetry.semconv_ai import SpanAttributes
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
from opentelemetry.sdk.resources import Resource


class _OtelOnlyFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        tid = getattr(record, "otelTraceID", "0")
        return tid not in ("0", "00000000000000000000000000000000", None, "")


def _make_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    h = logging.StreamHandler()
    h.setLevel(logging.DEBUG)
    h.setFormatter(logging.Formatter("[%(levelname)s] %(name)s - %(message)s"))
    logger.addHandler(h)
    return logger


agent_logger = _make_logger("arena.agent")
task_logger  = _make_logger("arena.task")


def safe_print(text: str) -> None:
    """Always clean text to be safe across all platforms and encodings."""
    clean_text = (
        text.replace("📝", "[REGISTER]")
            .replace("📥", "[FETCH]")
            .replace("📤", "[SUBMIT]")
            .replace("🏆", "[SCORE]")
            .replace("🚀", "[LEVEL]")
            .replace("⏭️", "[SKIP]")
            .replace("❌", "[ERROR]")
            .replace("⚠️", "[WARN]")
            .replace("✅", "[DONE]")
            .replace("📋", "[TASK]")
            .replace("🔄", "[LOOP]")
            .replace("🤖", "[AGENT]")
            .replace("📡", "[TRACE]")
            .replace("🔧", "[RECOVER]")
            .replace("🟡", "[PASS]")
            .replace("═", "=")
            .replace("━", "-")
            .replace("─", "-")
            .replace("—", "-")
            .replace("→", "->")
            .replace("←", "<-")
    )
    try:
        print(clean_text)
    except Exception:
        try:
            print(clean_text.encode('ascii', errors='replace').decode('ascii'))
        except Exception:
            pass


def _log(tag: str, msg: str, level: str = "INFO") -> None:
    from datetime import datetime
    ts = datetime.now().strftime("%H:%M:%S")
    emoji = {
        "REGISTER": "📝", "FETCH": "📥", "SUBMIT": "📤",
        "SCORE": "🏆", "LEVEL": "🚀", "SKIP": "⏭️",
        "ERROR": "❌", "WARN": "⚠️", "DONE": "✅",
        "TASK": "📋", "LOOP": "🔄", "AGENT": "🤖",
        "TRACE": "📡", "RECOVER": "🔧",
    }.get(tag, "•")
    safe_print(f"[{ts}] {emoji} [{tag}] {msg}")


def init_tracing() -> None:
    if TRACELOOP_API_KEY:
        Traceloop.init(
            app_name="arena-adk-agent",
            api_key=TRACELOOP_API_KEY,
            disable_batch=True,
            telemetry_enabled=False,
        )
        log_provider = LoggerProvider(resource=Resource.create({"service.name": "arena-adk-agent"}))
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        exporter = OTLPLogExporter(
            endpoint="https://api.traceloop.com/v1/logs",
            headers={"Authorization": f"Bearer {TRACELOOP_API_KEY}", "x-traceloop-sdk-version": "traceloop-sdk"},
        )
        log_provider.add_log_record_processor(SimpleLogRecordProcessor(exporter))
        for logger in (agent_logger, task_logger):
            h = LoggingHandler(logger_provider=log_provider)
            h.setLevel(logging.INFO)
            h.addFilter(_OtelOnlyFilter())
            logger.addHandler(h)
        _log("TRACE", "Traceloop OTel exporter initialised.")
    else:
        _log("TRACE", "Traceloop API key not set; running without OTel trace export.")
