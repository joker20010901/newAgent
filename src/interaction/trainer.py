"""Training data bridge for open chart-agent traces."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence

from newAgent.src.interaction.framework_contract import rl_action_space, rl_training_target
from newAgent.src.interaction.trace_logger import (
    open_trace_to_policy_triplet,
    open_trace_to_transition_record,
)


class InteractionTrainer:
    """Prepare SFT/RL datasets for the trainable InteractionPolicyAgent.

    This class intentionally does not implement heavy model training. It converts
    open traces into the data shapes consumed by Agent Lightning or SFT scripts.
    """

    def load_open_trace(self, path: str | Path) -> List[Dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        with Path(path).open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    rows.append(json.loads(line))
        return rows

    def to_agentlightning_records(self, traces: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for trace in traces:
            payload = dict(trace.get("trace_step") or trace)
            records.append(open_trace_to_transition_record(payload))
            records.append(open_trace_to_policy_triplet(payload))
        return records

    def to_sft_records(self, traces: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for trace in traces:
            payload = dict(trace.get("trace_step") or trace)
            action = payload.get("action") or {}
            records.append(
                {
                    "id": f"{payload.get('episode_id', 'episode')}:{payload.get('step_index', 0)}",
                    "messages": [
                        {"role": "user", "content": payload.get("prompt", "")},
                        {"role": "assistant", "content": json.dumps(action, ensure_ascii=False)},
                    ],
                    "target_action": action,
                    "reward": float(payload.get("reward") or 0.0),
                    "metadata": {
                        "task_id": payload.get("task_id"),
                        "step_index": payload.get("step_index"),
                        "verification": payload.get("verification") or {},
                        "failure_type": payload.get("failure_type", ""),
                        "interaction_plan": (payload.get("metadata") or {}).get("interaction_plan"),
                        "high_level_interaction_plan": payload.get("high_level_interaction_plan")
                        or (payload.get("metadata") or {}).get("high_level_interaction_plan"),
                        "static_chart_context": payload.get("static_chart_context")
                        or (payload.get("metadata") or {}).get("static_chart_context"),
                        "interaction_brief": payload.get("interaction_brief")
                        or (payload.get("metadata") or {}).get("interaction_brief"),
                        "grounded_action_refinement": (payload.get("metadata") or {}).get("grounded_action_refinement"),
                        "training_target": {
                            "module": "InteractionPolicyAgent",
                            "objective": "supervised_next_action_warm_start",
                        },
                        "success_strength": (payload.get("metadata") or {}).get("success_strength", ""),
                        "source": "open_trace",
                    },
                }
            )
        return records

    def to_rl_records(self, traces: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for trace in traces:
            payload = dict(trace.get("trace_step") or trace)
            records.append(
                {
                    "observation": {
                        "task_intent": payload.get("task_intent"),
                        "observation": payload.get("observation"),
                        "chart_state": payload.get("chart_state"),
                        "visual_scene": payload.get("visual_scene") or {},
                        "high_level_interaction_plan": payload.get("high_level_interaction_plan")
                        or (payload.get("metadata") or {}).get("high_level_interaction_plan")
                        or {},
                        "static_chart_context": payload.get("static_chart_context")
                        or (payload.get("metadata") or {}).get("static_chart_context")
                        or {},
                        "interaction_brief": payload.get("interaction_brief")
                        or (payload.get("metadata") or {}).get("interaction_brief")
                        or {},
                        "selected_plan": payload.get("selected_plan")
                        or (payload.get("metadata") or {}).get("selected_plan")
                        or {},
                        "grounding_candidates": payload.get("grounding_candidates") or [],
                        "candidate_build": payload.get("candidate_build")
                        or (payload.get("metadata") or {}).get("candidate_build")
                        or {},
                        "target_selection": payload.get("target_selection")
                        or (payload.get("metadata") or {}).get("target_selection")
                        or {},
                        "feedback_gate": payload.get("feedback_gate")
                        or (payload.get("metadata") or {}).get("feedback_gate")
                        or {},
                    },
                    "action": payload.get("action") or {},
                    "action_space": rl_action_space(),
                    "training_target": rl_training_target(),
                    "result": payload.get("execution_result") or {},
                    "next_observation": payload.get("next_observation") or payload.get("observation"),
                    "state_diff": payload.get("state_diff") or {},
                    "verification": payload.get("verification") or {},
                    "failure_type": payload.get("failure_type", ""),
                    "reward": float(payload.get("reward") or 0.0),
                    "done": (payload.get("verification") or {}).get("status") == "success",
                    "metadata": {
                        **dict(payload.get("metadata") or {}),
                        "failure_type": payload.get("failure_type", ""),
                        "source": "open_trace",
                    },
                }
            )
        return records

    def write_jsonl(self, records: Sequence[Dict[str, Any]], path: str | Path) -> Path:
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return output_path

    def package_open_trace(self, trace_path: str | Path, output_dir: str | Path) -> Dict[str, str]:
        traces = self.load_open_trace(trace_path)
        output_root = Path(output_dir)
        agentlightning_path = self.write_jsonl(
            self.to_agentlightning_records(traces),
            output_root / "agentlightning_records.jsonl",
        )
        sft_path = self.write_jsonl(self.to_sft_records(traces), output_root / "sft_records.jsonl")
        rl_path = self.write_jsonl(self.to_rl_records(traces), output_root / "rl_records.jsonl")
        return {
            "agentlightning_records": str(agentlightning_path),
            "sft_records": str(sft_path),
            "rl_records": str(rl_path),
        }


__all__ = ["InteractionTrainer"]
