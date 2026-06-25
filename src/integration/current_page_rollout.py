"""Current-page rollout harness for local trace inspection.

This module is intentionally a thin runtime helper, not a replacement for
Agent Lightning storage or training. It runs policy steps against the browser's
current page and formats the resulting step payloads into inspectable triplets.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from newAgent.src.integration.benchmark_report import (
    evaluate_benchmark_gates,
    summarize_interaction_benchmark,
    write_benchmark_report,
)
from newAgent.src.rl.env import ChartEnv
from newAgent.src.tasks import classify_task_spec


def open_trace_steps_from_step_payloads(payloads: Sequence[Dict[str, Any]]) -> list[Dict[str, Any]]:
    """Extract OpenTrace steps emitted by ChartEnv policy payloads."""
    steps: list[dict[str, Any]] = []
    for payload in payloads:
        open_trace = payload.get("open_trace")
        if isinstance(open_trace, dict) and open_trace:
            steps.append(open_trace)
            continue
        metadata = dict(payload.get("metadata") or {})
        metadata_open_trace = metadata.get("open_trace_step")
        if isinstance(metadata_open_trace, dict) and metadata_open_trace:
            steps.append(metadata_open_trace)
    return steps


def policy_triplet_from_step_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build a local prompt-response-reward record from one policy_step payload."""
    policy = dict(payload.get("policy") or {})
    observation = payload.get("observation")
    verification = payload.get("verification") or (payload.get("info") or {}).get("verification") or {}
    return {
        "record_type": "policy_triplet",
        "episode_id": payload.get("episode_id"),
        "task_id": payload.get("task_id"),
        "step_index": payload.get("step_index"),
        "done": payload.get("done", False),
        "prompt": {
            "raw_content": policy.get("prompt", ""),
            "observation": observation,
        },
        "response": {
            "raw_content": policy.get("raw_response"),
            "skill_action": policy.get("skill_action"),
        },
        "reward": payload.get("reward", 0.0),
        "metadata": {
            "verification": verification,
            "transition": {
                "action": payload.get("action"),
                "result": payload.get("result"),
                "done": payload.get("done", False),
            },
            "source": "current_page_rollout",
        },
    }


class CurrentPageRolloutHarness:
    """Run a task on an already-open browser page and export local records."""

    def __init__(self, browser: Any, *, max_steps: int = 8):
        self.browser = browser
        self.max_steps = max_steps

    def _write_jsonl(self, path: Path, records: Sequence[Dict[str, Any]]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return path

    def _write_json(self, path: Path, payload: Dict[str, Any]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def run(
        self,
        task: Any,
        *,
        raw_policy_responses: Optional[Any] = None,
        max_steps: Optional[int] = None,
        finish_on_success: bool = False,
        export_path: Optional[Path | str] = None,
        benchmark_report_path: Optional[Path | str] = None,
        benchmark_gate_config: Optional[Dict[str, Any]] = None,
        benchmark_gates_path: Optional[Path | str] = None,
    ) -> Dict[str, Any]:
        """Run a policy rollout against the browser's current page.

        The caller is responsible for opening/navigating the browser page before
        calling this method. `ChartEnv.reset()` will read that current page via
        screenshot and DOM probes.
        """
        task_spec = classify_task_spec(task)
        env = ChartEnv(self.browser, max_steps=max_steps or self.max_steps)
        reset_payload = env.reset(task_spec)
        terminal_payload = env.policy_rollout(
            raw_policy_responses=raw_policy_responses,
            max_steps=max_steps,
            finish_on_success=finish_on_success,
            return_steps=True,
        )
        step_payloads = list(terminal_payload.get("policy_steps") or [])
        open_trace_steps = open_trace_steps_from_step_payloads(step_payloads)
        benchmark_report = summarize_interaction_benchmark(open_trace_steps)
        benchmark_gates = (
            evaluate_benchmark_gates(benchmark_report, **benchmark_gate_config)
            if benchmark_gate_config is not None
            else None
        )
        transitions = [transition.to_dict() for transition in env.trajectory]
        policy_triplets = [policy_triplet_from_step_payload(payload) for payload in step_payloads]
        records = [
            {
                "record_type": "current_page_rollout",
                "task_spec": task_spec.to_dict(),
                "reset": {
                    "task": reset_payload.get("task"),
                    "rollout_id": reset_payload.get("rollout_id"),
                    "attempt_id": reset_payload.get("attempt_id"),
                    "planned_steps": reset_payload.get("planned_steps"),
                },
                "terminal": {
                    "episode_id": terminal_payload.get("episode_id"),
                    "task_id": terminal_payload.get("task_id"),
                    "reward": terminal_payload.get("reward", 0.0),
                    "done": terminal_payload.get("done", False),
                    "verification": terminal_payload.get("verification"),
                },
            },
            *transitions,
            *policy_triplets,
        ]
        saved_path = self._write_jsonl(Path(export_path), records) if export_path else None
        saved_benchmark_report_path = (
            write_benchmark_report(Path(benchmark_report_path), benchmark_report)
            if benchmark_report_path
            else None
        )
        saved_benchmark_gates_path = (
            self._write_json(Path(benchmark_gates_path), benchmark_gates)
            if benchmark_gates_path and benchmark_gates is not None
            else None
        )
        return {
            "task_spec": task_spec,
            "reset": reset_payload,
            "terminal": terminal_payload,
            "transitions": transitions,
            "policy_triplets": policy_triplets,
            "open_trace_steps": open_trace_steps,
            "benchmark_report": benchmark_report,
            "benchmark_gates": benchmark_gates,
            "records": records,
            "export_path": str(saved_path) if saved_path else None,
            "benchmark_report_path": str(saved_benchmark_report_path) if saved_benchmark_report_path else None,
            "benchmark_gates_path": str(saved_benchmark_gates_path) if saved_benchmark_gates_path else None,
        }


def run_current_page_rollout(browser: Any, task: Any, **kwargs: Any) -> Dict[str, Any]:
    """Convenience wrapper for one current-page policy rollout."""
    return CurrentPageRolloutHarness(browser, max_steps=kwargs.pop("max_steps", 8)).run(task, **kwargs)


__all__ = [
    "CurrentPageRolloutHarness",
    "open_trace_steps_from_step_payloads",
    "policy_triplet_from_step_payload",
    "run_current_page_rollout",
]
