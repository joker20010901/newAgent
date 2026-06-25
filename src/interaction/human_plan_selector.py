"""Human-in-the-loop plan selection checkpoint."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, Iterable, Optional

from newAgent.src.interaction.models import CandidatePlan, PlanSelection


HumanPlanCallback = Callable[[Dict[str, Any]], Dict[str, Any]]


class HumanPlanSelector:
    """Select a Stage 1 plan via auto mode or a human/UI callback."""

    def __init__(self, *, mode: str = "auto", callback: Optional[HumanPlanCallback] = None) -> None:
        self.mode = mode
        self.callback = callback

    def select(
        self,
        *,
        candidate_plans: Iterable[CandidatePlan | Dict[str, Any]],
        interaction_brief: Dict[str, Any],
    ) -> PlanSelection:
        plans = [self._plan_dict(plan) for plan in candidate_plans]
        if self.mode != "auto" and self.callback is not None:
            payload = {
                "checkpoint": "plan_selection",
                "mode": self.mode,
                "candidate_plans": plans,
                "interaction_brief": dict(interaction_brief or {}),
            }
            response = dict(self.callback(payload) or {})
            selected_plan_id = str(response.get("selected_plan_id") or self._default_plan_id(plans))
            decision = str(response.get("decision") or response.get("user_decision") or "approve")
            feedback = str(response.get("user_feedback") or response.get("human_feedback") or "")
            return PlanSelection(
                selected_plan_id=selected_plan_id,
                checkpoint="plan_selection",
                mode=self.mode,
                decision=decision,
                user_decision=decision,
                human_feedback=feedback,
                user_feedback=feedback,
                timestamp=float(response.get("timestamp") or time.time()),
                requires_replanning=decision in {"revise", "reject", "replan"},
                metadata={"source": "HumanPlanSelector.callback"},
            )
        selected_plan_id = self._default_plan_id(plans)
        return PlanSelection(
            selected_plan_id=selected_plan_id,
            checkpoint="plan_selection",
            mode="auto",
            decision="auto_approve",
            user_decision="auto_approve",
            timestamp=time.time(),
            requires_replanning=False,
            metadata={"source": "HumanPlanSelector.auto"},
        )

    def _default_plan_id(self, plans: list[Dict[str, Any]]) -> str:
        return str((plans[0] or {}).get("plan_id") or "") if plans else ""

    def _plan_dict(self, plan: CandidatePlan | Dict[str, Any]) -> Dict[str, Any]:
        return plan.to_dict() if hasattr(plan, "to_dict") else dict(plan or {})


__all__ = ["HumanPlanCallback", "HumanPlanSelector"]
