"""LLM-backed gate for deciding whether a failure requires Stage 1 replanning."""

from __future__ import annotations

import os
from typing import Any, Callable, Dict, Optional

from newAgent.src.utils.vlm_client import VLMClient


LLMStage1ReplanCallable = Callable[[Dict[str, Any]], Dict[str, Any]]


class Stage1ReplanGate:
    """Judge whether a Stage 2 failure is local or caused by a Stage 1 mistake."""

    VALID_FAILURE_SCOPES = {
        "local_grounding",
        "local_execution",
        "local_observation",
        "local_verification",
        "plan_or_chart_understanding",
        "task_intent",
        "unknown",
    }

    def __init__(
        self,
        *,
        use_llm: Optional[bool] = None,
        llm_client: Optional[Any] = None,
        llm_fn: Optional[LLMStage1ReplanCallable] = None,
        override_confidence_threshold: float = 0.65,
    ) -> None:
        self.use_llm = self._resolve_use_llm(use_llm)
        self.llm_client = llm_client
        self.llm_fn = llm_fn
        self.override_confidence_threshold = override_confidence_threshold

    def judge(
        self,
        *,
        high_level_plan: Optional[Dict[str, Any]],
        static_chart_context: Optional[Dict[str, Any]],
        selected_plan: Optional[Dict[str, Any]],
        interaction_brief: Optional[Dict[str, Any]],
        action: Optional[Dict[str, Any]],
        target_selection: Optional[Dict[str, Any]],
        execution_result: Optional[Dict[str, Any]],
        state_diff: Optional[Dict[str, Any]],
        verification: Optional[Dict[str, Any]],
        recovery: Optional[Dict[str, Any]],
        history: Optional[list[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Return a structured judgement for Stage 1 replanning."""

        payload = self._build_payload(
            high_level_plan=high_level_plan,
            static_chart_context=static_chart_context,
            selected_plan=selected_plan,
            interaction_brief=interaction_brief,
            action=action,
            target_selection=target_selection,
            execution_result=execution_result,
            state_diff=state_diff,
            verification=verification,
            recovery=recovery,
            history=history,
        )
        if self.use_llm:
            judgement = self._llm_judge(payload)
            if judgement.get("source") == "llm":
                return judgement

        return self._rule_fallback(payload, source="rule_fallback")

    def apply_to_recovery(
        self,
        recovery: Optional[Dict[str, Any]],
        judgement: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Merge a Stage 1 judgement into recovery hints before feedback routing."""

        merged = dict(recovery or {})
        judgement = dict(judgement or {})
        merged["stage1_replan_gate"] = judgement
        if not judgement.get("should_replan_stage1"):
            return merged

        hints = list(merged.get("hints") or [])
        reason = str(judgement.get("reason") or judgement.get("rationale") or "").strip()
        if reason:
            hints.append(reason)
        for item in judgement.get("evidence") or []:
            hints.append(str(item))

        merged.update(
            {
                "should_retry": True,
                "retry_scope": "stage1",
                "strategy": judgement.get("strategy") or "llm_stage1_replan",
                "failure_type": judgement.get("failure_type") or "stage1_plan_or_understanding_error",
                "preserve_skill": False,
                "preserve_target": False,
                "hints": hints,
            }
        )
        return merged

    def _build_payload(
        self,
        *,
        high_level_plan: Optional[Dict[str, Any]],
        static_chart_context: Optional[Dict[str, Any]],
        selected_plan: Optional[Dict[str, Any]],
        interaction_brief: Optional[Dict[str, Any]],
        action: Optional[Dict[str, Any]],
        target_selection: Optional[Dict[str, Any]],
        execution_result: Optional[Dict[str, Any]],
        state_diff: Optional[Dict[str, Any]],
        verification: Optional[Dict[str, Any]],
        recovery: Optional[Dict[str, Any]],
        history: Optional[list[Dict[str, Any]]],
    ) -> Dict[str, Any]:
        return {
            "role": "Stage1ReplanGate",
            "instruction": (
                "Decide whether the failed chart interaction should stay in the Stage 2 loop "
                "or revisit Stage 1. Stage 1 should be revisited only when the task intent, "
                "static chart understanding, high-level plan, selected tool family, or target "
                "semantics are likely wrong. Return JSON with should_replan_stage1, "
                "failure_scope, reason, confidence, evidence, optional failure_type, and optional strategy."
            ),
            "high_level_plan": dict(high_level_plan or {}),
            "static_chart_context": dict(static_chart_context or {}),
            "selected_plan": dict(selected_plan or {}),
            "interaction_brief": dict(interaction_brief or {}),
            "action": dict(action or {}),
            "target_selection": dict(target_selection or {}),
            "execution_result": dict(execution_result or {}),
            "state_diff": dict(state_diff or {}),
            "verification": dict(verification or {}),
            "recovery": dict(recovery or {}),
            "history": list(history or []),
            "allowed_failure_scopes": sorted(self.VALID_FAILURE_SCOPES),
        }

    def _llm_judge(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if self.llm_fn is not None:
                raw = self.llm_fn(payload)
            else:
                client = self.llm_client or VLMClient()
                raw = client.chat(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a Stage 1 replanning gate for an interactive chart agent. "
                                "Return only JSON. Be conservative: choose Stage 1 only for global "
                                "intent, plan, chart-understanding, or tool-family errors."
                            ),
                        },
                        {"role": "user", "content": str(payload)},
                    ],
                    response_format="json",
                )
        except Exception as exc:
            raw = {"error": str(exc), "source": "llm_exception"}

        if not isinstance(raw, dict) or raw.get("error"):
            fallback = self._rule_fallback(payload, source="rule_fallback_after_llm_error")
            fallback["llm_error"] = raw
            return fallback
        return self._normalize_llm_judgement(raw, payload)

    def _normalize_llm_judgement(self, raw: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        confidence = self._coerce_float(raw.get("confidence"), default=0.0)
        should_replan = bool(raw.get("should_replan_stage1"))
        if should_replan and confidence < self.override_confidence_threshold and not raw.get("override_rule_recovery"):
            should_replan = False

        failure_scope = str(raw.get("failure_scope") or "unknown").strip()
        if failure_scope not in self.VALID_FAILURE_SCOPES:
            failure_scope = "unknown"

        current_recovery = dict(payload.get("recovery") or {})
        return {
            "should_replan_stage1": should_replan,
            "retry_scope": "stage1" if should_replan else str(current_recovery.get("retry_scope") or "policy"),
            "strategy": "llm_stage1_replan" if should_replan else "stage2_local_recovery",
            "failure_type": str(raw.get("failure_type") or current_recovery.get("failure_type") or ""),
            "failure_scope": failure_scope,
            "reason": str(raw.get("reason") or raw.get("rationale") or ""),
            "confidence": confidence,
            "evidence": list(raw.get("evidence") or []),
            "source": "llm",
            "raw_llm": raw,
        }

    def _rule_fallback(self, payload: Dict[str, Any], *, source: str) -> Dict[str, Any]:
        recovery = dict(payload.get("recovery") or {})
        action = dict(payload.get("action") or {})
        params = dict(action.get("params") or {})
        target_failure = str(params.get("target_selection_failure") or "")
        should_replan = recovery.get("retry_scope") == "stage1" or target_failure == "no_compatible_candidate"
        failure_scope = "plan_or_chart_understanding" if should_replan else "unknown"
        return {
            "should_replan_stage1": bool(should_replan),
            "retry_scope": "stage1" if should_replan else str(recovery.get("retry_scope") or "policy"),
            "strategy": "rule_stage1_replan" if should_replan else "stage2_local_recovery",
            "failure_type": str(recovery.get("failure_type") or target_failure or ""),
            "failure_scope": failure_scope,
            "reason": (
                "Rule fallback detected that the selected high-level plan/tool has no compatible target."
                if should_replan
                else "Rule fallback keeps the failure inside Stage 2."
            ),
            "confidence": 0.5,
            "evidence": [target_failure] if target_failure else [],
            "source": source,
        }

    def _resolve_use_llm(self, use_llm: Optional[bool]) -> bool:
        if use_llm is not None:
            return bool(use_llm)
        value = os.getenv("NEWAGENT_STAGE1_REPLAN_LLM", "").strip().lower()
        return value in {"1", "true", "yes", "on"}

    def _coerce_float(self, value: Any, *, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default


__all__ = ["LLMStage1ReplanCallable", "Stage1ReplanGate"]
