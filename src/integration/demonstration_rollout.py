"""Pre-SFT demonstration rollout helpers.

These helpers collect trajectories from externally supplied expert/teacher
actions. They intentionally avoid calling the current policy model for action
selection, which is the right mode before supervised fine-tuning exists.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from newAgent.src.integration.current_page_rollout import policy_triplet_from_step_payload
from newAgent.src.rl.env import ChartEnv
from newAgent.src.runtime import RuntimeBackendFactory


def normalize_demonstration_actions(actions: Sequence[Any]) -> list[Dict[str, Any]]:
    """Normalize expert/teacher actions into policy-response dictionaries."""
    normalized: list[Dict[str, Any]] = []
    for action in actions:
        if hasattr(action, "to_dict"):
            action = action.to_dict()
        if not isinstance(action, dict):
            raise TypeError(f"Demonstration action must be a dict-like object, got {type(action)}")
        if "skill" not in action:
            raise ValueError("Demonstration action must contain a 'skill' field")
        normalized.append(
            {
                "skill": action["skill"],
                "params": dict(action.get("params") or {}),
                "reason": str(action.get("reason") or action.get("description") or ""),
                "confidence": float(action.get("confidence", 1.0) or 0.0),
            }
        )
    return normalized


def mark_demonstration_triplet(
    triplet: Dict[str, Any],
    *,
    source: str = "pre_sft_demonstration",
    demonstrator: str = "expert",
) -> Dict[str, Any]:
    """Attach collection-mode metadata to a policy triplet."""
    record = dict(triplet)
    metadata = dict(record.get("metadata") or {})
    metadata["source"] = source
    metadata["collection_mode"] = "demonstration"
    metadata["demonstrator"] = demonstrator
    record["metadata"] = metadata
    return record


class DemonstrationRolloutHarness:
    """Run one task using supplied expert/teacher actions instead of the policy model."""

    def __init__(self, runtime_backend: Any, *, max_steps: int = 8):
        self.runtime_backend = runtime_backend
        self.max_steps = max_steps

    def _write_jsonl(self, path: Path, records: Sequence[Dict[str, Any]]) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return path

    def run(
        self,
        task: Any,
        *,
        demonstration_actions: Sequence[Any],
        max_steps: Optional[int] = None,
        finish_on_success: bool = False,
        export_path: Optional[Path | str] = None,
        demonstrator: str = "expert",
    ) -> Dict[str, Any]:
        """Collect a pre-SFT rollout from explicit demonstration actions."""
        actions = normalize_demonstration_actions(demonstration_actions)
        if not actions:
            raise ValueError("At least one demonstration action is required for pre-SFT collection")

        env = ChartEnv(runtime_backend=self.runtime_backend, max_steps=max_steps or self.max_steps)
        reset_payload = env.reset(task)
        terminal_payload = env.policy_rollout(
            raw_policy_responses=actions,
            max_steps=max_steps or len(actions),
            finish_on_success=finish_on_success,
            return_steps=True,
        )
        step_payloads = list(terminal_payload.get("policy_steps") or [])
        transitions = [transition.to_dict() for transition in env.trajectory]
        policy_triplets = [
            mark_demonstration_triplet(policy_triplet_from_step_payload(payload), demonstrator=demonstrator)
            for payload in step_payloads
        ]
        records = [
            {
                "record_type": "demonstration_rollout",
                "collection_mode": "demonstration",
                "demonstrator": demonstrator,
                "task_spec": reset_payload["task_spec"].to_dict(),
                "runtime_backend": reset_payload["task_spec"].metadata.get("runtime_backend", {}),
                "demonstration_actions": actions,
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
        return {
            "task_spec": reset_payload["task_spec"],
            "reset": reset_payload,
            "terminal": terminal_payload,
            "transitions": transitions,
            "policy_triplets": policy_triplets,
            "records": records,
            "export_path": str(saved_path) if saved_path else None,
        }


def collect_demonstration_rollout(
    backend: Any,
    task: Any,
    demonstration_actions: Sequence[Any],
    **kwargs: Any,
) -> Dict[str, Any]:
    """Create a backend from a spec/object and collect one demonstration rollout."""
    runtime_backend = RuntimeBackendFactory().create(backend)
    return DemonstrationRolloutHarness(
        runtime_backend,
        max_steps=int(kwargs.pop("max_steps", 8)),
    ).run(task, demonstration_actions=demonstration_actions, **kwargs)


__all__ = [
    "DemonstrationRolloutHarness",
    "collect_demonstration_rollout",
    "mark_demonstration_triplet",
    "normalize_demonstration_actions",
]
