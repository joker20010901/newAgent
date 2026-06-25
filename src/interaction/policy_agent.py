"""Single trainable policy agent for chart interactions."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from newAgent.src.interaction.models import GroundingCandidate, InteractionPlan, PolicyContext
from newAgent.src.policy import build_policy_prompt, parse_policy_action
from newAgent.src.rl.schema import SkillAction


PolicyCallable = Callable[[str, PolicyContext], Any]


class InteractionPolicyAgent:
    """Single policy layer that can be replaced by an SFT/RL model."""

    def __init__(self, policy_fn: Optional[PolicyCallable] = None) -> None:
        self.policy_fn = policy_fn

    def decide(
        self,
        context: PolicyContext,
        *,
        plan: Optional[InteractionPlan] = None,
        raw_policy_response: Optional[Any] = None,
    ) -> Dict[str, Any]:
        observation = dict(context.observation)
        candidates = [item.to_dict() for item in context.grounding_candidates]
        grounded_target = observation.get("grounded_target")
        observation["task_intent"] = context.task_intent.to_dict()
        observation["task_level"] = context.task_intent.task_level
        observation["analytic_task_type"] = context.task_intent.analytic_task_type
        observation["secondary_task_types"] = list(context.task_intent.secondary_task_types)
        observation["success_type"] = context.task_intent.success_type
        observation["interaction_forms"] = list(context.task_intent.interaction_forms)
        observation["allowed_skills"] = list(context.task_intent.allowed_skills)
        observation["chart_state"] = context.chart_state.to_dict()
        observation["visual_scene"] = context.visual_scene.to_dict() if context.visual_scene is not None else {}
        observation["grounding_candidates"] = candidates
        observation["grounded_target"] = grounded_target
        observation["last_verification"] = dict(context.last_verification or {})
        observation["recovery_hints"] = dict(context.recovery_hints or {})
        plan = plan or self.plan(context)
        observation["interaction_plan"] = plan.to_dict()

        prompt = build_policy_prompt(
            observation,
            history=context.history,
            grounded_target=grounded_target,
        )
        if raw_policy_response is None:
            if self.policy_fn is not None:
                raw_policy_response = self.policy_fn(prompt, context)
            else:
                raw_policy_response = self._heuristic_response(context, plan=plan)

        action = parse_policy_action(
            raw_policy_response,
            allowed_skills=context.task_intent.allowed_skills,
        )
        return {
            "prompt": prompt,
            "raw_response": raw_policy_response,
            "action": action,
            "plan": plan,
        }

    def plan(self, context: PolicyContext) -> InteractionPlan:
        """Create a stable skill-level plan before coordinate refinement."""
        primary_skill = self._skill_from_intent(context)
        target_semantics = dict(context.task_intent.target_hints or {})
        recovery_hints = dict(context.recovery_hints or {})
        return InteractionPlan(
            plan_id=f"{context.task_intent.task_id}:{context.observation.get('step_index', 0)}",
            task_id=context.task_intent.task_id,
            intent_family=context.task_intent.intent_family,
            target_semantics=target_semantics,
            primary_skill=primary_skill,
            success_type=context.task_intent.success_type,
            allowed_skills=list(context.task_intent.allowed_skills),
            fallback_skills=[
                skill
                for skill in context.task_intent.allowed_skills
                if skill not in {primary_skill, "stop"}
            ][:3],
            constraints={
                "preserve_skill_on_coordinate_failure": True,
                "retry_scope": recovery_hints.get("retry_scope", ""),
                "requires_grounding": primary_skill in {"hover", "click", "vision_brush", "drag_control"},
            },
            confidence=self._plan_confidence(context, primary_skill),
            rationale=(
                f"Use {primary_skill} for {context.task_intent.success_type} based on task intent and chart state."
            ),
            metadata={"source": "InteractionPolicyAgent.plan"},
        )

    def _skill_from_intent(self, context: PolicyContext) -> str:
        intent = context.task_intent
        allowed = list(intent.allowed_skills or [])
        final_skill = self._final_skill_from_intent(context)
        sequence_skill = self._skill_from_sequence(context, final_skill=final_skill)
        success_type = str(intent.success_type or "")
        recovery = dict(context.recovery_hints or {})
        visual_scene = context.visual_scene.to_dict() if context.visual_scene is not None else {}

        if recovery.get("retry_scope") in {"grounding", "resolver", "executor"}:
            previous = dict(recovery.get("previous_action") or {})
            previous_skill = str(previous.get("skill") or "")
            if previous_skill in allowed and previous_skill == final_skill:
                return previous_skill

        for skill in visual_scene.get("recommended_skills") or []:
            if skill in allowed:
                return skill

        if sequence_skill in allowed:
            return sequence_skill

        if final_skill in allowed:
            return final_skill

        for skill in allowed:
            if skill != "stop":
                return skill
        return "vision_analyze"

    def _final_skill_from_intent(self, context: PolicyContext) -> str:
        intent = context.task_intent
        allowed = list(intent.allowed_skills or [])
        success_type = str(intent.success_type or "")
        instruction = str(intent.instruction or "").lower()
        target_terms = set((intent.target_hints or {}).get("target_terms") or [])
        preferred = ""
        if success_type == "tooltip_visible":
            preferred = "hover"
        elif success_type == "click_hit":
            preferred = "click"
        elif success_type == "region_iou":
            preferred = "vision_brush"
        elif success_type == "ui_state_change":
            if "slider" in instruction or "range" in instruction or "drag" in instruction:
                preferred = "drag_control"
            elif target_terms & {"legend", "filter", "button"} or any(term in instruction for term in ("click", "select", "filter", "legend", "button")):
                preferred = "click"
            else:
                preferred = "click"
        elif success_type == "view_state":
            if "zoom" in instruction:
                preferred = "zoom"
            elif "pan" in instruction:
                preferred = "pan"
            else:
                preferred = "scroll"
        elif success_type == "target_visible":
            preferred = "locate_region" if "locate_region" in allowed else "scroll"
        elif success_type == "answer_quality":
            preferred = "vision_analyze"

        if preferred in allowed:
            return preferred
        for skill in allowed:
            if skill != "stop":
                return skill
        return "vision_analyze"

    def _skill_from_sequence(self, context: PolicyContext, *, final_skill: str) -> str:
        sequence = list((context.task_intent.metadata or {}).get("interaction_sequence") or [])
        if not sequence:
            return ""
        skills = self._sequence_skills(sequence, allowed=context.task_intent.allowed_skills)
        if not skills:
            return ""
        if final_skill and skills[-1] != final_skill and final_skill in context.task_intent.allowed_skills:
            skills.append(final_skill)
        history = [item for item in context.history or [] if item.get("skill") and item.get("skill") != "stop"]
        index = min(len(history), len(skills) - 1)
        return skills[index]

    def _sequence_skills(self, sequence: list[dict[str, Any]], *, allowed: list[str]) -> list[str]:
        mapping = {
            "click": "click",
            "filter": "click",
            "hover": "hover",
            "brush": "vision_brush",
            "zoom": "zoom",
            "pan": "pan",
            "scroll": "scroll",
        }
        skills: list[str] = []
        for item in sequence:
            skill = mapping.get(str(item.get("action") or ""))
            if not skill or skill not in allowed:
                continue
            if not skills or skills[-1] != skill:
                skills.append(skill)
        return skills

    def _plan_confidence(self, context: PolicyContext, primary_skill: str) -> float:
        confidence = 0.35
        if primary_skill in context.task_intent.allowed_skills:
            confidence += 0.25
        if context.chart_state.chart_type != "unknown":
            confidence += 0.1
        if context.chart_state.marks or context.chart_state.controls or context.chart_state.legends:
            confidence += 0.1
        if context.recovery_hints:
            confidence -= 0.05
        return max(0.05, min(confidence, 0.9))

    def _heuristic_response(self, context: PolicyContext, *, plan: Optional[InteractionPlan] = None) -> Dict[str, Any]:
        candidate = context.grounding_candidates[0] if context.grounding_candidates else None
        plan = plan or self.plan(context)
        planned_skill = plan.primary_skill or "vision_analyze"
        if planned_skill in {"scroll", "zoom", "pan"}:
            params: dict[str, Any] = {}
            if planned_skill == "zoom":
                params["scale"] = 1.2
            else:
                params["direction"] = "down" if planned_skill == "scroll" else "right"
            return {
                "skill": planned_skill,
                "params": params,
                "reason": "Use the planned view action before coordinate grounding.",
                "confidence": max(0.25, plan.confidence),
            }
        if planned_skill in {"hover", "click", "vision_brush", "drag_control", "locate_region"}:
            return {
                "skill": planned_skill,
                "params": {"requires_grounding": True},
                "reason": "Use the planned skill; precise target will be supplied by CandidateGroundedTargetSelector.",
                "confidence": max(0.25, plan.confidence),
            }
        if candidate is None:
            return {
                "skill": "vision_analyze",
                "params": {
                    "focus": context.task_intent.instruction,
                    "expected_output": "summary",
                },
                "reason": "No grounded target is available yet.",
                "confidence": 0.25,
            }

        if candidate.required_skill == "vision_brush" and candidate.bbox:
            return {
                "skill": "vision_brush",
                "params": {
                    "target_region": {
                        "description": candidate.description,
                        "bbox": candidate.bbox,
                        "coordinate_space": candidate.coordinate_space,
                    },
                    "verification_hint": {
                        "candidate_id": candidate.candidate_id,
                        "source": candidate.source,
                    },
                },
                "reason": f"Brush grounded candidate: {candidate.description}",
                "confidence": candidate.confidence,
            }
        recovery_hints = dict(context.recovery_hints or {})
        if (
            candidate.required_skill == "hover"
            and candidate.bbox
            and str(recovery_hints.get("strategy") or "") == "reground_hover_point"
        ):
            hover_point = self._bbox_center(candidate.bbox)
            return {
                "skill": "hover",
                "params": {
                    "coordinate_space": candidate.coordinate_space,
                    "hover_point": hover_point,
                    "target_bbox": candidate.bbox,
                    "recovery_hint": {
                        "failure_type": recovery_hints.get("failure_type"),
                        "strategy": recovery_hints.get("strategy"),
                    },
                },
                "reason": f"Retry hover after verifier feedback: {candidate.description}",
                "confidence": max(candidate.confidence, 0.72),
            }
        if candidate.required_skill == "hover" and (candidate.point or candidate.bbox):
            params: dict[str, Any] = {"coordinate_space": candidate.coordinate_space}
            if candidate.point:
                params["hover_point"] = candidate.point
            if candidate.bbox:
                params["target_bbox"] = candidate.bbox
            return {
                "skill": "hover",
                "params": params,
                "reason": f"Hover grounded candidate: {candidate.description}",
                "confidence": candidate.confidence,
            }
        if (
            candidate.required_skill == "click"
            and candidate.bbox
            and str(recovery_hints.get("strategy") or "") == "reground_click_target"
        ):
            click_point = self._bbox_center(candidate.bbox)
            return {
                "skill": "click",
                "params": {
                    "coordinate_space": candidate.coordinate_space,
                    "click_point": click_point,
                    "target_bbox": candidate.bbox,
                    "recovery_hint": {
                        "failure_type": recovery_hints.get("failure_type"),
                        "strategy": recovery_hints.get("strategy"),
                    },
                },
                "reason": f"Retry click after verifier feedback: {candidate.description}",
                "confidence": max(candidate.confidence, 0.72),
            }
        if candidate.required_skill == "click" and (candidate.point or candidate.bbox):
            params = {"coordinate_space": candidate.coordinate_space}
            if candidate.point:
                params["click_point"] = candidate.point
            if candidate.bbox:
                params["target_bbox"] = candidate.bbox
            return {
                "skill": "click",
                "params": params,
                "reason": f"Click grounded candidate: {candidate.description}",
                "confidence": candidate.confidence,
            }
        if candidate.required_skill == "drag_control":
            drag_params = dict((candidate.evidence or {}).get("drag_params") or {})
            params = {
                "coordinate_space": candidate.coordinate_space,
                "target_bbox": candidate.bbox,
                **drag_params,
                "verification_hint": {
                    "candidate_id": candidate.candidate_id,
                    "source": candidate.source,
                },
            }
            return {
                "skill": "drag_control",
                "params": params,
                "reason": f"Drag grounded control candidate: {candidate.description}",
                "confidence": candidate.confidence,
            }
        if candidate.required_skill in {"scroll", "zoom", "pan"}:
            params = dict((candidate.evidence or {}).get("navigation_params") or {})
            if not params:
                params = {"direction": "down"} if candidate.required_skill != "zoom" else {"scale": 1.2}
            return {
                "skill": candidate.required_skill,
                "params": params,
                "reason": f"Navigate based on candidate: {candidate.description}",
                "confidence": candidate.confidence,
            }
        return {
            "skill": "vision_analyze",
            "params": {
                "focus": candidate.description or context.task_intent.instruction,
                "expected_output": "target",
            },
            "reason": "Inspect grounded chart target before acting.",
            "confidence": max(0.25, candidate.confidence * 0.8),
        }

    def _bbox_center(self, bbox: list[float]) -> list[float]:
        return [
            (float(bbox[0]) + float(bbox[2])) / 2.0,
            (float(bbox[1]) + float(bbox[3])) / 2.0,
        ]


__all__ = ["InteractionPolicyAgent", "PolicyCallable"]
