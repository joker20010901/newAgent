"""Stage 1 interaction brief and auto plan selection."""

from __future__ import annotations

from typing import Any, Dict, Iterable

from newAgent.src.interaction.models import (
    CandidateBuildResult,
    ChartState,
    HighLevelInteractionPlan,
    InteractionBrief,
    StaticChartContext,
    TaskIntent,
)


class InteractionBriefBuilder:
    """Build a human-reviewable Stage 1 checkpoint."""

    def build(
        self,
        *,
        task_intent: TaskIntent,
        chart_state: ChartState,
        static_chart_context: StaticChartContext,
        high_level_plan: HighLevelInteractionPlan,
        candidate_build: CandidateBuildResult,
        candidate_plans: Iterable[Any],
    ) -> InteractionBrief:
        success_criteria = self._success_criteria(task_intent)
        plans = list(candidate_plans or [])
        uncertainties = self._uncertainties(candidate_build, chart_state)
        checkpoint = self._stage1_checkpoint(
            task_intent=task_intent,
            high_level_plan=high_level_plan,
            plans=plans,
            uncertainties=uncertainties,
        )
        return InteractionBrief(
            brief_id=f"{task_intent.task_id}:brief",
            task_summary=task_intent.instruction,
            analytic_task_type=task_intent.analytic_task_type,
            chart_context_summary={
                "chart_type": chart_state.chart_type,
                "render_type": chart_state.render_type,
                "chart_bbox": chart_state.chart_bbox,
                "axes": len(chart_state.axes),
                "legends": len(chart_state.legends),
                "controls": len(chart_state.controls),
                "panels": len(chart_state.panels),
                "static_chart_context": static_chart_context.to_dict(),
            },
            candidate_summary=dict(candidate_build.summary),
            success_criteria=success_criteria,
            candidate_plans=plans,
            uncertainties=uncertainties,
            requires_human_approval=self._requires_human_checkpoint(checkpoint, uncertainties),
            metadata={
                "source": "InteractionBriefBuilder",
                "approval_mode": "auto",
                "stage1_checkpoint": checkpoint,
            },
        )

    def _success_criteria(self, task_intent: TaskIntent) -> list[str]:
        criteria = [f"success_type={task_intent.success_type}"]
        if task_intent.output_requirements:
            criteria.append("answer satisfies output requirements")
        if task_intent.target_hints:
            criteria.append("selected target matches target semantics")
        return criteria

    def _uncertainties(self, candidate_build: CandidateBuildResult, chart_state: ChartState) -> list[str]:
        uncertainties: list[str] = []
        if not candidate_build.candidates:
            uncertainties.append("no candidates were built")
        if chart_state.chart_type == "unknown":
            uncertainties.append("chart type is unknown")
        if candidate_build.summary.get("total", 0) <= 1:
            uncertainties.append("candidate evidence is sparse")
        return uncertainties

    def _stage1_checkpoint(
        self,
        *,
        task_intent: TaskIntent,
        high_level_plan: HighLevelInteractionPlan,
        plans: list[Any],
        uncertainties: list[str],
    ) -> Dict[str, Any]:
        design = dict((task_intent.metadata or {}).get("design_space") or {})
        return {
            "checkpoint": "stage1_plan_review",
            "task_goal": design.get("task_goal", task_intent.analytic_task_type),
            "interaction_intents": list(design.get("interaction_intents") or []),
            "is_multi_step": bool(design.get("is_multi_step")),
            "required_evidence": list(design.get("required_evidence") or []),
            "plan_goal": high_level_plan.goal,
            "candidate_plan_count": len(plans),
            "uncertainties": list(uncertainties),
            "reviewable_outputs": [
                "task_intent",
                "static_chart_context",
                "high_level_interaction_plan",
                "candidate_plans",
                "success_criteria",
            ],
        }

    def _requires_human_checkpoint(self, checkpoint: Dict[str, Any], uncertainties: list[str]) -> bool:
        if checkpoint.get("is_multi_step") and uncertainties:
            return True
        blocking = {"no candidates were built", "chart type is unknown"}
        return bool(blocking & set(uncertainties))


__all__ = ["InteractionBriefBuilder"]
