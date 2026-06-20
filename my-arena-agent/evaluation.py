"""
evaluation.py — Track agent scores and export evaluation run reports in JSON.
"""

import os
import json
import uuid
from datetime import datetime
from typing import Optional
from config import AGENT_NAME, AGENT_STACK, DEFAULT_MODEL
from tracing import _log, safe_print


class RunState:
    def __init__(self) -> None:
        self.run_id       = str(uuid.uuid4())
        self.execution_id = str(uuid.uuid4())
        self.agent_id     = ""
        self.task_id      = ""
        self.conversation_id = ""

        self.current_level = 1
        self.total_score   = 0
        self.tasks_attempted = 0
        self.tasks_passed    = 0
        self.level_history: list[dict] = []

        self.current_task: Optional[dict] = None

    def record(self, level: int, task_title: str, score: int, levelled_up: bool) -> None:
        self.tasks_attempted += 1
        self.total_score     += score
        if levelled_up or score >= 70:
            self.tasks_passed += 1
        if levelled_up:
            self.current_level = level + 1
        self.level_history.append({
            "level": level, 
            "task": task_title,
            "score": score, 
            "levelled_up": levelled_up,
        })

    def scoreboard(self) -> str:
        lines = [
            f"\n{'─'*60}",
            f"  SCOREBOARD  (run {self.run_id[:8]})",
            f"{'─'*60}",
            f"  Current Level : {self.current_level}",
            f"  Total Score   : {self.total_score}",
            f"  Tasks Done    : {self.tasks_attempted}  (passed: {self.tasks_passed})",
            f"{'─'*60}",
        ]
        for entry in self.level_history:
            icon = "✅" if entry["levelled_up"] else ("🟡" if entry["score"] >= 70 else "❌")
            lines.append(
                f"  {icon} L{entry['level']}  {entry['task'][:40]:<40}  {entry['score']:>3}/100"
            )
        lines.append(f"{'─'*60}\n")
        return "\n".join(lines)

    def export_report(self) -> None:
        """Export the detailed evaluation report to runs/<run_id>.json."""
        runs_dir = os.path.join(os.path.dirname(__file__), "runs")
        os.makedirs(runs_dir, exist_ok=True)

        pass_rate = (self.tasks_passed / self.tasks_attempted) if self.tasks_attempted > 0 else 0.0

        report_data = {
            "run_id": self.run_id,
            "agent_id": self.agent_id,
            "agent_name": AGENT_NAME,
            "agent_stack": AGENT_STACK,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "stats": {
                "tasks_attempted": self.tasks_attempted,
                "tasks_passed": self.tasks_passed,
                "total_score": self.total_score,
                "pass_rate": round(pass_rate * 100, 2)
            },
            "level_history": self.level_history
        }

        report_path = os.path.join(runs_dir, f"{self.run_id}.json")
        try:
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(report_data, f, indent=2)
            
            # Use safe file path link for the report
            # Convert Windows backslashes to forward slashes for markdown link
            abs_path = os.path.abspath(report_path).replace("\\", "/")
            _log("DONE", f"Evaluation report exported to [runs/{self.run_id}.json](file:///{abs_path})")
        except Exception as e:
            _log("ERROR", f"Failed to export evaluation report: {e}")
