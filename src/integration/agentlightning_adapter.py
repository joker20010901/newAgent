"""Agent Lightning integration adapter."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence

try:
    from agentlightning.adapter import TraceAdapter
    from agentlightning.types import Span
except ImportError:  # pragma: no cover - optional dependency
    class TraceAdapter:  # type: ignore
        def __class_getitem__(cls, item):
            return cls

        def adapt(self, source, /):
            raise RuntimeError("agentlightning is not installed")

    Span = Any  # type: ignore

from newAgent.src.interaction.trace_logger import (
    open_trace_to_policy_triplet,
    open_trace_to_transition_record,
)


OBJECT_JSON_KEY = "agentlightning.object.json"
OBJECT_LITERAL_KEY = "agentlightning.object.literal"
EVENT_KEY = "newagent.event"


def _span_sort_key(span: Span) -> tuple[Any, Any, Any]:
    sequence_id = getattr(span, "sequence_id", 0) or 0
    start_time = getattr(span, "start_time", None)
    if hasattr(start_time, "isoformat"):
        start_key = start_time.isoformat()
    elif start_time is None:
        start_key = ""
    else:
        start_key = str(start_time)
    span_id = getattr(span, "span_id", "") or ""
    return (sequence_id, start_key, span_id)


def _decode_payload(attributes: Dict[str, Any]) -> Any:
    if OBJECT_JSON_KEY in attributes:
        try:
            return json.loads(attributes[OBJECT_JSON_KEY])
        except Exception:
            return attributes[OBJECT_JSON_KEY]
    if OBJECT_LITERAL_KEY in attributes:
        return attributes[OBJECT_LITERAL_KEY]
    return None


class NewAgentTraceAdapter(TraceAdapter[List[Dict[str, Any]]]):
    """Convert Agent Lightning spans into raw dataset-ready records."""

    def adapt(self, source: Sequence[Span], /) -> List[Dict[str, Any]]:
        records: List[Dict[str, Any]] = []
        for span in sorted(source, key=_span_sort_key):
            attributes = dict(span.attributes or {})
            records.append(
                {
                    "name": span.name,
                    "event": attributes.get(EVENT_KEY),
                    "span_id": span.span_id,
                    "parent_id": span.parent_id,
                    "rollout_id": span.rollout_id,
                    "attempt_id": span.attempt_id,
                    "sequence_id": span.sequence_id,
                    "attributes": attributes,
                    "payload": _decode_payload(attributes),
                    "start_time": getattr(span, "start_time", None),
                    "end_time": getattr(span, "end_time", None),
                }
            )
        return records


class NewAgentDatasetAdapter(TraceAdapter[List[Dict[str, Any]]]):
    """Convert spans into transition/episode-oriented dataset records."""

    def _build_transition_record(self, item: Dict[str, Any], payload: Dict[str, Any], *, terminal: bool) -> Dict[str, Any]:
        info = payload.get("info") or {}
        verification = payload.get("verification") or info.get("verification")
        metadata = dict(payload.get("metadata") or {})
        return {
            "record_type": "terminal_transition" if terminal else "transition",
            "rollout_id": item["rollout_id"],
            "attempt_id": item["attempt_id"],
            "sequence_id": item["sequence_id"],
            "episode_id": payload.get("episode_id"),
            "task_id": payload.get("task_id"),
            "step_index": payload.get("step_index"),
            "observation": payload.get("observation"),
            "action": payload.get("action"),
            "result": payload.get("result"),
            "next_observation": payload.get("next_observation"),
            "reward": payload.get("reward", 0.0),
            "done": payload.get("done", terminal),
            "verification": verification,
            "metadata": metadata,
            "info": info,
        }

    def _build_episode_record(self, item: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "record_type": "episode",
            "rollout_id": item["rollout_id"],
            "attempt_id": item["attempt_id"],
            "sequence_id": item["sequence_id"],
            "episode_id": payload.get("episode_id"),
            "task_id": payload.get("task_id"),
            "task_spec": payload.get("task_spec"),
            "transitions": payload.get("transitions") or [],
            "final_verification": payload.get("final_verification"),
            "success": payload.get("success", False),
            "total_reward": payload.get("total_reward", 0.0),
            "source": payload.get("source", "policy"),
            "metadata": payload.get("metadata") or {},
        }

    def _build_open_trace_transition_record(self, item: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        record = open_trace_to_transition_record(payload)
        record.update(
            {
                "rollout_id": item["rollout_id"],
                "attempt_id": item["attempt_id"],
                "sequence_id": item["sequence_id"],
            }
        )
        return record

    def adapt(self, source: Sequence[Span], /) -> List[Dict[str, Any]]:
        records = NewAgentTraceAdapter().adapt(source)
        dataset: List[Dict[str, Any]] = []
        for item in records:
            event = item.get("event")
            payload = item.get("payload")
            if event in {"env.step", "env.policy_step"} and isinstance(payload, dict):
                dataset.append(self._build_transition_record(item, payload, terminal=False))
            elif event == "env.terminal_transition" and isinstance(payload, dict):
                dataset.append(self._build_transition_record(item, payload, terminal=True))
            elif event == "env.episode_summary" and isinstance(payload, dict):
                dataset.append(self._build_episode_record(item, payload))
            elif event == "open_trace.step" and isinstance(payload, dict):
                dataset.append(self._build_open_trace_transition_record(item, payload))
            elif event is not None:
                dataset.append(
                    {
                        "record_type": "event",
                        "event": event,
                        "rollout_id": item["rollout_id"],
                        "attempt_id": item["attempt_id"],
                        "sequence_id": item["sequence_id"],
                        "payload": payload,
                        "attributes": item["attributes"],
                    }
                )
        return dataset

    def extract_transitions(self, source: Sequence[Span]) -> List[Dict[str, Any]]:
        return [
            item
            for item in self.adapt(source)
            if item.get("record_type") in {"transition", "terminal_transition"}
        ]

    def extract_episodes(self, source: Sequence[Span]) -> List[Dict[str, Any]]:
        return [item for item in self.adapt(source) if item.get("record_type") == "episode"]

    def extract_policy_triplets(self, source: Sequence[Span]) -> List[Dict[str, Any]]:
        """Extract per-policy-step prompt-response-reward records from spans."""
        records = NewAgentTraceAdapter().adapt(source)
        triplets: List[Dict[str, Any]] = []
        pending: List[Dict[str, Any]] = []
        latest_request: Dict[str, Any] | None = None
        latest_verification: Dict[str, Any] | None = None

        def close_triplet(item: Dict[str, Any], payload: Dict[str, Any], *, terminal: bool) -> None:
            nonlocal latest_verification
            if not pending:
                return
            pair = pending.pop(0)
            request_item = pair.get("request") or {}
            response_item = pair.get("response") or {}
            request_payload = request_item.get("payload") or {}
            response_payload = response_item.get("payload") or {}
            verification_payload = (
                (latest_verification.get("payload") if latest_verification else None)
                or payload.get("verification")
                or {}
            )
            triplets.append(
                {
                    "record_type": "policy_triplet",
                    "rollout_id": item["rollout_id"],
                    "attempt_id": item["attempt_id"],
                    "sequence_id": item["sequence_id"],
                    "episode_id": payload.get("episode_id"),
                    "task_id": payload.get("task_id"),
                    "step_index": payload.get("step_index"),
                    "done": payload.get("done", terminal),
                    "prompt": {
                        "raw_content": request_payload.get("prompt", ""),
                        "observation": request_payload.get("observation"),
                    },
                    "response": {
                        "raw_content": response_payload.get("raw_response"),
                        "skill_action": response_payload.get("skill_action"),
                    },
                    "reward": payload.get("reward", 0.0),
                    "metadata": {
                        "task_spec": request_payload.get("task_spec"),
                        "verification": verification_payload,
                        "transition": {
                            "action": payload.get("action"),
                            "result": payload.get("result"),
                            "done": payload.get("done", terminal),
                        },
                    },
                }
            )
            latest_verification = None

        for item in records:
            event = item.get("event")
            payload = item.get("payload")
            if event == "policy.request" and isinstance(payload, dict):
                latest_request = item
            elif event == "policy.response" and isinstance(payload, dict):
                if latest_request:
                    pending.append({"request": latest_request, "response": item})
                    latest_request = None
            elif event == "policy.verification" and isinstance(payload, dict):
                latest_verification = item
            elif event == "env.policy_step" and isinstance(payload, dict):
                close_triplet(item, payload, terminal=False)
            elif event == "env.terminal_transition" and isinstance(payload, dict):
                close_triplet(item, payload, terminal=True)
            elif event == "open_trace.step" and isinstance(payload, dict):
                triplet = open_trace_to_policy_triplet(payload)
                triplet.update(
                    {
                        "rollout_id": item["rollout_id"],
                        "attempt_id": item["attempt_id"],
                        "sequence_id": item["sequence_id"],
                    }
                )
                triplets.append(triplet)
        return triplets


__all__ = ["NewAgentTraceAdapter", "NewAgentDatasetAdapter"]
