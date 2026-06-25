"""Open trace logging for chart interaction episodes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.interaction.framework_contract import rl_action_space, rl_training_target
from newAgent.src.interaction.models import OpenTraceStep


class OpenTraceLogger:
    """Append-only in-memory and optional JSONL trace logger."""

    def __init__(self, path: Optional[str | Path] = None) -> None:
        self.path = Path(path) if path else None
        self.steps: list[OpenTraceStep] = []

    def append(self, step: OpenTraceStep) -> OpenTraceStep:
        self.steps.append(step)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(step.to_dict(), ensure_ascii=False) + "\n")
        return step

    def to_dicts(self) -> List[Dict[str, Any]]:
        return [step.to_dict() for step in self.steps]

    def to_sft_records(self) -> List[Dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for step in self.steps:
            payload = step.to_dict()
            records.append(
                {
                    "messages": [
                        {"role": "user", "content": payload["prompt"]},
                        {
                            "role": "assistant",
                            "content": json.dumps(payload["action"], ensure_ascii=False),
                        },
                    ],
                    "metadata": {
                        "task_id": payload["task_id"],
                        "step_index": payload["step_index"],
                        "verification": payload["verification"],
                        "failure_type": payload.get("failure_type", ""),
                        "reward": payload["reward"],
                        "training_target": {
                            "module": "InteractionPolicyAgent",
                            "objective": "supervised_next_action_warm_start",
                        },
                        "interaction_plan": (payload.get("metadata") or {}).get("interaction_plan"),
                        "high_level_interaction_plan": payload.get("high_level_interaction_plan")
                        or (payload.get("metadata") or {}).get("high_level_interaction_plan"),
                        "static_chart_context": payload.get("static_chart_context")
                        or (payload.get("metadata") or {}).get("static_chart_context"),
                        "interaction_brief": payload.get("interaction_brief")
                        or (payload.get("metadata") or {}).get("interaction_brief"),
                        "selected_plan": payload.get("selected_plan")
                        or (payload.get("metadata") or {}).get("selected_plan"),
                        "feedback_gate": payload.get("feedback_gate")
                        or (payload.get("metadata") or {}).get("feedback_gate"),
                        "candidate_build": payload.get("candidate_build")
                        or (payload.get("metadata") or {}).get("candidate_build"),
                        "target_selection": payload.get("target_selection")
                        or (payload.get("metadata") or {}).get("target_selection"),
                        "parameter_resolution": payload.get("parameter_resolution")
                        or (payload.get("metadata") or {}).get("parameter_resolution"),
                        "grounded_action_refinement": (payload.get("metadata") or {}).get("grounded_action_refinement"),
                        "success_strength": (payload.get("metadata") or {}).get("success_strength", ""),
                    },
                }
            )
        return records

    def to_rl_records(self) -> List[Dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for step in self.steps:
            payload = step.to_dict()
            records.append(
                {
                    "observation": {
                        "task_intent": payload["task_intent"],
                        "observation": payload["observation"],
                        "chart_state": payload["chart_state"],
                        "visual_scene": payload.get("visual_scene") or {},
                        "high_level_interaction_plan": payload.get("high_level_interaction_plan") or {},
                        "static_chart_context": payload.get("static_chart_context") or {},
                        "interaction_brief": payload.get("interaction_brief") or {},
                        "selected_plan": payload.get("selected_plan") or {},
                        "grounding_candidates": payload["grounding_candidates"],
                        "candidate_build": payload.get("candidate_build") or {},
                        "target_selection": payload.get("target_selection") or {},
                        "feedback_gate": payload.get("feedback_gate") or {},
                    },
                    "action": payload["action"],
                    "action_space": rl_action_space(),
                    "training_target": rl_training_target(),
                    "result": payload["execution_result"],
                    "next_observation": payload.get("next_observation") or payload["observation"],
                    "state_diff": payload.get("state_diff") or {},
                    "verification": payload["verification"],
                    "failure_type": payload.get("failure_type", ""),
                    "reward": payload["reward"],
                    "done": payload["verification"].get("status") == "success",
                    "metadata": {
                        **dict(payload.get("metadata") or {}),
                        "candidate_build": payload.get("candidate_build") or {},
                        "target_selection": payload.get("target_selection") or {},
                        "feedback_gate": payload.get("feedback_gate") or {},
                        "parameter_resolution": payload.get("parameter_resolution") or {},
                    },
                }
            )
        return records

    def to_agentlightning_records(self) -> List[Dict[str, Any]]:
        """Export open trace steps in the existing Agent Lightning dataset shape."""
        records: list[dict[str, Any]] = []
        for step in self.steps:
            payload = step.to_dict()
            records.append(open_trace_to_transition_record(payload))
            records.append(open_trace_to_policy_triplet(payload))
        return records

    @staticmethod
    def load_jsonl(path: str | Path) -> List[Dict[str, Any]]:
        records: list[dict[str, Any]] = []
        with Path(path).open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    records.append(json.loads(line))
        return records


def open_trace_to_transition_record(payload: Dict[str, Any]) -> Dict[str, Any]:
    verification = dict(payload.get("verification") or {})
    action = dict(payload.get("action") or {})
    execution_result = dict(payload.get("execution_result") or {})
    failure_type = str(payload.get("failure_type") or (payload.get("recovery") or {}).get("failure_type") or "")
    done = verification.get("status") == "success" or action.get("skill") == "stop"
    return {
        "record_type": "terminal_transition" if done else "transition",
        "episode_id": payload.get("episode_id"),
        "task_id": payload.get("task_id"),
        "step_index": payload.get("step_index"),
        "observation": payload.get("observation"),
        "action": action,
        "action_space": rl_action_space(),
        "training_target": rl_training_target(),
        "result": execution_result,
        "next_observation": payload.get("next_observation") or payload.get("observation"),
        "state_diff": payload.get("state_diff") or {},
        "reward": payload.get("reward", 0.0),
        "done": done,
        "verification": verification,
        "failure_type": failure_type,
            "metadata": {
                **dict(payload.get("metadata") or {}),
                "task_intent": payload.get("task_intent"),
                "chart_state": payload.get("chart_state"),
                "visual_scene": payload.get("visual_scene") or {},
                "high_level_interaction_plan": payload.get("high_level_interaction_plan") or {},
                "static_chart_context": payload.get("static_chart_context") or {},
                "grounding_candidates": payload.get("grounding_candidates") or [],
            "resolved_action": payload.get("resolved_action") or {},
            "state_diff": payload.get("state_diff") or {},
            "recovery": payload.get("recovery") or {},
            "failure_type": failure_type,
            "source": "open_trace",
        },
        "info": {"verification": verification},
    }


def open_trace_to_policy_triplet(payload: Dict[str, Any]) -> Dict[str, Any]:
    verification = dict(payload.get("verification") or {})
    action = dict(payload.get("action") or {})
    execution_result = dict(payload.get("execution_result") or {})
    failure_type = str(payload.get("failure_type") or (payload.get("recovery") or {}).get("failure_type") or "")
    done = verification.get("status") == "success" or action.get("skill") == "stop"
    return {
        "record_type": "policy_triplet",
        "episode_id": payload.get("episode_id"),
        "task_id": payload.get("task_id"),
        "step_index": payload.get("step_index"),
        "done": done,
        "prompt": {
            "raw_content": payload.get("prompt", ""),
            "observation": payload.get("observation"),
        },
        "response": {
            "raw_content": payload.get("raw_policy_response"),
            "skill_action": action,
        },
        "action_space": rl_action_space(),
        "training_target": rl_training_target(),
        "reward": payload.get("reward", 0.0),
        "failure_type": failure_type,
            "metadata": {
                "verification": verification,
            "transition": {
                "action": action,
                "result": execution_result,
                "done": done,
            },
                "task_intent": payload.get("task_intent"),
                "chart_state": payload.get("chart_state"),
                "visual_scene": payload.get("visual_scene") or {},
                "high_level_interaction_plan": payload.get("high_level_interaction_plan") or {},
                "static_chart_context": payload.get("static_chart_context") or {},
                "grounding_candidates": payload.get("grounding_candidates") or [],
            "resolved_action": payload.get("resolved_action") or {},
            "state_diff": payload.get("state_diff") or {},
            "recovery": payload.get("recovery") or {},
            "failure_type": failure_type,
            "source": "open_trace",
        },
    }


__all__ = ["OpenTraceLogger", "open_trace_to_policy_triplet", "open_trace_to_transition_record"]
