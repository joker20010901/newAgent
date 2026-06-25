"""Batch rollout helpers for sample generation and quality inspection."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence

from newAgent.src.integration.current_page_rollout import CurrentPageRolloutHarness
from newAgent.src.integration.current_page_rollout import open_trace_steps_from_step_payloads
from newAgent.src.integration.current_page_rollout import policy_triplet_from_step_payload
from newAgent.src.integration.benchmark_report import (
    evaluate_benchmark_gates,
    summarize_interaction_benchmark,
    write_benchmark_report,
)
from newAgent.src.rl.env import ChartEnv
from newAgent.src.runtime import RuntimeBackendFactory


def _write_json(path: Path, payload: Dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_jsonl(path: Path, rows: Sequence[Dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def triplet_quality_report(policy_triplets: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize obvious training-data issues in policy triplets."""
    rewards = [float(item.get("reward", 0.0) or 0.0) for item in policy_triplets]
    skills: dict[str, int] = {}
    statuses: dict[str, int] = {}
    issue_counts = {
        "missing_prompt": 0,
        "missing_skill_action": 0,
        "missing_verification": 0,
        "non_positive_reward": 0,
    }
    for item in policy_triplets:
        prompt = (item.get("prompt") or {}).get("raw_content", "")
        skill_action = (item.get("response") or {}).get("skill_action")
        verification = (item.get("metadata") or {}).get("verification") or {}
        status = verification.get("status", "missing")
        statuses[status] = statuses.get(status, 0) + 1
        if isinstance(skill_action, dict):
            skill = str(skill_action.get("skill") or "missing")
            skills[skill] = skills.get(skill, 0) + 1
        else:
            issue_counts["missing_skill_action"] += 1
        if not prompt:
            issue_counts["missing_prompt"] += 1
        if not verification:
            issue_counts["missing_verification"] += 1
        if float(item.get("reward", 0.0) or 0.0) <= 0:
            issue_counts["non_positive_reward"] += 1

    return {
        "record_count": len(policy_triplets),
        "avg_reward": mean(rewards) if rewards else 0.0,
        "min_reward": min(rewards) if rewards else 0.0,
        "max_reward": max(rewards) if rewards else 0.0,
        "skills": skills,
        "verification_statuses": statuses,
        "issue_counts": issue_counts,
        "ready_for_tiny_sft": bool(policy_triplets)
        and issue_counts["missing_prompt"] == 0
        and issue_counts["missing_skill_action"] == 0
        and issue_counts["missing_verification"] == 0,
    }


class BatchCurrentPageRolloutRunner:
    """Run multiple tasks through a current-page harness and export records."""

    def __init__(self, harness: CurrentPageRolloutHarness):
        self.harness = harness

    def run(
        self,
        tasks: Iterable[Any],
        *,
        raw_policy_responses: Optional[Sequence[Any]] = None,
        export_dir: Optional[Path | str] = None,
        max_steps: Optional[int] = None,
        benchmark_gate_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        results: List[Dict[str, Any]] = []
        all_records: List[Dict[str, Any]] = []
        all_triplets: List[Dict[str, Any]] = []
        all_open_trace_steps: List[Dict[str, Any]] = []
        responses = list(raw_policy_responses or [])

        for index, task in enumerate(tasks):
            task_responses = responses[index] if index < len(responses) else None
            result = self.harness.run(
                task,
                raw_policy_responses=task_responses,
                max_steps=max_steps,
            )
            results.append(result)
            all_records.extend(result.get("records") or [])
            all_triplets.extend(result.get("policy_triplets") or [])
            all_open_trace_steps.extend(result.get("open_trace_steps") or [])

        report = triplet_quality_report(all_triplets)
        benchmark_report = summarize_interaction_benchmark(all_open_trace_steps)
        benchmark_gates = (
            evaluate_benchmark_gates(benchmark_report, **benchmark_gate_config)
            if benchmark_gate_config is not None
            else None
        )
        export_paths: Dict[str, str] = {}
        if export_dir:
            root = Path(export_dir)
            export_paths["records"] = str(_write_jsonl(root / "records.jsonl", all_records))
            export_paths["policy_triplets"] = str(_write_jsonl(root / "policy_triplets.jsonl", all_triplets))
            export_paths["open_trace"] = str(_write_jsonl(root / "open_trace.jsonl", all_open_trace_steps))
            export_paths["quality_report"] = str(_write_json(root / "quality_report.json", report))
            export_paths["benchmark_report"] = str(write_benchmark_report(root / "benchmark_report.json", benchmark_report))
            if benchmark_gates is not None:
                export_paths["benchmark_gates"] = str(_write_json(root / "benchmark_gates.json", benchmark_gates))

        return {
            "results": results,
            "records": all_records,
            "policy_triplets": all_triplets,
            "open_trace_steps": all_open_trace_steps,
            "quality_report": report,
            "benchmark_report": benchmark_report,
            "benchmark_gates": benchmark_gates,
            "export_paths": export_paths,
        }


class RolloutHarness:
    """Run one task against any RuntimeBackend."""

    def __init__(self, runtime_backend: Any, *, max_steps: int = 8):
        self.runtime_backend = runtime_backend
        self.max_steps = max_steps

    def run(
        self,
        task: Any,
        *,
        raw_policy_responses: Optional[Any] = None,
        max_steps: Optional[int] = None,
        finish_on_success: bool = False,
    ) -> Dict[str, Any]:
        env = ChartEnv(runtime_backend=self.runtime_backend, max_steps=max_steps or self.max_steps)
        reset_payload = env.reset(task)
        terminal_payload = env.policy_rollout(
            raw_policy_responses=raw_policy_responses,
            max_steps=max_steps,
            finish_on_success=finish_on_success,
            return_steps=True,
        )
        step_payloads = list(terminal_payload.get("policy_steps") or [])
        open_trace_steps = open_trace_steps_from_step_payloads(step_payloads)
        transitions = [transition.to_dict() for transition in env.trajectory]
        policy_triplets = [policy_triplet_from_step_payload(payload) for payload in step_payloads]
        records = [
            {
                "record_type": "runtime_rollout",
                "task_spec": reset_payload["task_spec"].to_dict(),
                "runtime_backend": reset_payload["task_spec"].metadata.get("runtime_backend", {}),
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
        return {
            "task_spec": reset_payload["task_spec"],
            "reset": reset_payload,
            "terminal": terminal_payload,
            "transitions": transitions,
            "policy_triplets": policy_triplets,
            "open_trace_steps": open_trace_steps,
            "benchmark_report": summarize_interaction_benchmark(open_trace_steps),
            "records": records,
        }


class BatchRolloutRunner:
    """Run multiple tasks across backend specs and export inspectable records."""

    def __init__(self, backend_factory: Optional[RuntimeBackendFactory] = None, *, max_steps: int = 8):
        self.backend_factory = backend_factory or RuntimeBackendFactory()
        self.max_steps = max_steps

    def run(
        self,
        items: Iterable[Dict[str, Any]],
        *,
        export_dir: Optional[Path | str] = None,
        benchmark_gate_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        results: List[Dict[str, Any]] = []
        all_records: List[Dict[str, Any]] = []
        all_triplets: List[Dict[str, Any]] = []
        all_open_trace_steps: List[Dict[str, Any]] = []

        for item in items:
            backend = self.backend_factory.create(item["backend"])
            harness = RolloutHarness(backend, max_steps=int(item.get("max_steps") or self.max_steps))
            result = harness.run(
                item["task"],
                raw_policy_responses=item.get("raw_policy_responses"),
                max_steps=item.get("max_steps"),
                finish_on_success=bool(item.get("finish_on_success", False)),
            )
            results.append(result)
            all_records.extend(result.get("records") or [])
            all_triplets.extend(result.get("policy_triplets") or [])
            all_open_trace_steps.extend(result.get("open_trace_steps") or [])

        report = triplet_quality_report(all_triplets)
        benchmark_report = summarize_interaction_benchmark(all_open_trace_steps)
        benchmark_gates = (
            evaluate_benchmark_gates(benchmark_report, **benchmark_gate_config)
            if benchmark_gate_config is not None
            else None
        )
        export_paths: Dict[str, str] = {}
        if export_dir:
            root = Path(export_dir)
            export_paths["records"] = str(_write_jsonl(root / "records.jsonl", all_records))
            export_paths["policy_triplets"] = str(_write_jsonl(root / "policy_triplets.jsonl", all_triplets))
            export_paths["open_trace"] = str(_write_jsonl(root / "open_trace.jsonl", all_open_trace_steps))
            export_paths["quality_report"] = str(_write_json(root / "quality_report.json", report))
            export_paths["benchmark_report"] = str(write_benchmark_report(root / "benchmark_report.json", benchmark_report))
            if benchmark_gates is not None:
                export_paths["benchmark_gates"] = str(_write_json(root / "benchmark_gates.json", benchmark_gates))

        return {
            "results": results,
            "records": all_records,
            "policy_triplets": all_triplets,
            "open_trace_steps": all_open_trace_steps,
            "quality_report": report,
            "benchmark_report": benchmark_report,
            "benchmark_gates": benchmark_gates,
            "export_paths": export_paths,
        }


__all__ = [
    "BatchRolloutRunner",
    "BatchCurrentPageRolloutRunner",
    "RolloutHarness",
    "triplet_quality_report",
]
