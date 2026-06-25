"""Multi-plan generation for Stage 1 interaction planning."""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, Iterable, List, Optional

from newAgent.src.interaction.models import CandidatePlan, TaskIntent


PlanGeneratorCallable = Callable[[Dict[str, Any]], Any]


class MultiPlanGenerator:
    """Generate high-level candidate plans without coordinates or bboxes."""

    def __init__(self, generator_fn: Optional[PlanGeneratorCallable] = None) -> None:
        self.generator_fn = generator_fn

    def generate(
        self,
        *,
        task_intent: TaskIntent,
        chart_context: Dict[str, Any],
        candidate_summary: Dict[str, Any],
        visual_scene: Optional[Dict[str, Any]] = None,
        primary_tool: str = "",
        history: Optional[Iterable[Dict[str, Any]]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
    ) -> List[CandidatePlan]:
        payload = {
            "task_intent": task_intent.to_dict(),
            "chart_context": dict(chart_context or {}),
            "visual_scene": dict(visual_scene or {}),
            "candidate_summary": dict(candidate_summary or {}),
            "primary_tool": primary_tool,
            "history": list(history or []),
            "recovery_hints": dict(recovery_hints or {}),
            "instruction": (
                "Generate 2-3 coordinate-free long-horizon candidate plans from the provided "
                "task intent, static chart context, visual scene, candidate summary, history, "
                "and recovery hints. Each plan should include subgoals with goal, inputs, "
                "expected_evidence, recommended_tool, verification, output, and fallbacks. "
                "Do not output bbox, x/y, drag paths, or final pixel coordinates."
            ),
        }
        if self.generator_fn is not None:
            generated = self._coerce_plans(self.generator_fn(payload), task_intent=task_intent)
            if generated:
                return generated
        return self._heuristic_plans(
            task_intent=task_intent,
            chart_context=chart_context,
            candidate_summary=candidate_summary,
            visual_scene=visual_scene or {},
            primary_tool=primary_tool,
            recovery_hints=recovery_hints or {},
        )

    def _heuristic_plans(
        self,
        *,
        task_intent: TaskIntent,
        chart_context: Dict[str, Any],
        candidate_summary: Dict[str, Any],
        visual_scene: Dict[str, Any],
        primary_tool: str,
        recovery_hints: Dict[str, Any],
    ) -> List[CandidatePlan]:
        primary_tool = primary_tool or self._tool_from_intent(task_intent)
        success = self._success_criteria(task_intent)
        context_evidence = self._context_evidence(chart_context, visual_scene, candidate_summary)
        direct_subgoals = self._direct_subgoals(
            task_intent=task_intent,
            primary_tool=primary_tool,
            context_evidence=context_evidence,
        )
        direct = CandidatePlan(
            plan_id=f"{task_intent.task_id}:plan_direct",
            name="Context-grounded verified execution",
            steps=self._steps_from_subgoals(direct_subgoals),
            subgoals=direct_subgoals,
            expected_tools=[primary_tool, "observe_state", "verify"],
            success_criteria=success,
            fallbacks=self._fallbacks(candidate_summary, recovery_hints),
            risk=self._risk(candidate_summary),
            rationale=(
                "Use the parsed task intent, cached chart context, and generated candidates to "
                "move directly into a verified interaction without emitting coordinates in Stage 1."
            ),
            confidence=self._confidence(chart_context, candidate_summary),
            metadata={
                "source": "MultiPlanGenerator",
                "strategy": "direct",
                "planner_inputs": self._planner_input_summary(chart_context, visual_scene, candidate_summary),
            },
        )
        inspect_subgoals = self._inspect_first_subgoals(
            task_intent=task_intent,
            primary_tool=primary_tool,
            context_evidence=context_evidence,
        )
        inspect = CandidatePlan(
            plan_id=f"{task_intent.task_id}:plan_inspect_first",
            name="Evidence-first inspection before interaction",
            steps=self._steps_from_subgoals(inspect_subgoals),
            subgoals=inspect_subgoals,
            expected_tools=["vision_analyze", primary_tool, "observe_state", "verify"],
            success_criteria=success,
            fallbacks=self._fallbacks(candidate_summary, recovery_hints),
            risk="Requires one extra reasoning step but reduces wrong-target risk.",
            rationale=(
                "Prefer this plan when chart semantics, target candidates, or visual encodings are "
                "uncertain and should be inspected before manipulation."
            ),
            confidence=max(0.2, self._confidence(chart_context, candidate_summary) - 0.1),
            metadata={
                "source": "MultiPlanGenerator",
                "strategy": "inspect_first",
                "planner_inputs": self._planner_input_summary(chart_context, visual_scene, candidate_summary),
            },
        )
        plans = [direct, inspect]
        sequence_plan = self._sequence_plan(
            task_intent=task_intent,
            primary_tool=primary_tool,
            success=success,
            candidate_summary=candidate_summary,
            chart_context=chart_context,
            visual_scene=visual_scene,
            recovery_hints=recovery_hints,
        )
        if sequence_plan is not None:
            plans.insert(0, sequence_plan)
        return plans

    def _sequence_plan(
        self,
        *,
        task_intent: TaskIntent,
        primary_tool: str,
        success: List[str],
        candidate_summary: Dict[str, Any],
        chart_context: Dict[str, Any],
        visual_scene: Dict[str, Any],
        recovery_hints: Dict[str, Any],
    ) -> Optional[CandidatePlan]:
        design = dict((task_intent.metadata or {}).get("design_space") or {})
        sequence = list((task_intent.metadata or {}).get("interaction_sequence") or [])
        if not design.get("is_multi_step") and len(sequence) < 2:
            return None
        actions = self._sequence_actions(sequence, fallback_tool=primary_tool)
        if not actions:
            return None
        subgoals = self._sequence_subgoals(
            task_intent=task_intent,
            actions=actions,
            design=design,
            context_evidence=self._context_evidence(chart_context, visual_scene, candidate_summary),
        )
        return CandidatePlan(
            plan_id=f"{task_intent.task_id}:plan_sequence",
            name="Long-horizon sequential verified interaction",
            steps=self._steps_from_subgoals(subgoals),
            subgoals=subgoals,
            expected_tools=[*actions, "observe_state", "verify"],
            success_criteria=success,
            fallbacks=self._fallbacks(candidate_summary, recovery_hints),
            risk=self._risk(candidate_summary),
            rationale=(
                "The task contains multiple interaction intents or an explicit action sequence, "
                "so execution should be organized into verified subgoals instead of one flat action."
            ),
            confidence=max(0.35, self._confidence({}, candidate_summary) - 0.05),
            metadata={
                "source": "MultiPlanGenerator",
                "strategy": "sequence",
                "interaction_intents": list(design.get("interaction_intents") or []),
                "is_multi_step": True,
                "planner_inputs": self._planner_input_summary(chart_context, visual_scene, candidate_summary),
            },
        )

    def _coerce_plans(self, payload: Any, *, task_intent: TaskIntent) -> List[CandidatePlan]:
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                return []
        if isinstance(payload, dict):
            payload = payload.get("candidate_plans") or payload.get("plans") or []
        if not isinstance(payload, list):
            return []
        plans: list[CandidatePlan] = []
        for index, item in enumerate(payload):
            if isinstance(item, CandidatePlan):
                plans.append(item)
                continue
            if not isinstance(item, dict):
                continue
            plan_id = str(item.get("plan_id") or f"{task_intent.task_id}:plan_{index}")
            subgoals = self._clean_dict_list(item.get("subgoals") or item.get("goals") or [])
            fallbacks = self._clean_dict_list(item.get("fallbacks") or item.get("recovery_branches") or [])
            steps = [str(step) for step in item.get("steps") or []]
            if not steps and subgoals:
                steps = self._steps_from_subgoals(subgoals)
            expected_tools = [str(tool) for tool in item.get("expected_tools") or []]
            if not expected_tools and subgoals:
                expected_tools = self._tools_from_subgoals(subgoals)
            plans.append(
                CandidatePlan(
                    plan_id=plan_id,
                    name=str(item.get("name") or item.get("title") or plan_id),
                    steps=steps,
                    subgoals=subgoals,
                    expected_tools=expected_tools,
                    success_criteria=[str(criterion) for criterion in item.get("success_criteria") or []],
                    fallbacks=fallbacks,
                    risk=str(item.get("risk") or ""),
                    rationale=str(item.get("rationale") or item.get("reason") or ""),
                    confidence=float(item.get("confidence") or 0.0),
                    metadata={**dict(item.get("metadata") or {}), "source": "generator_fn"},
                )
            )
        return plans

    def _direct_subgoals(
        self,
        *,
        task_intent: TaskIntent,
        primary_tool: str,
        context_evidence: List[str],
    ) -> List[Dict[str, Any]]:
        return [
            self._subgoal(
                "confirm_intent_and_context",
                "Confirm the user goal, analytic task type, success criteria, and relevant static chart context.",
                ["task_intent", "static_chart_context", "visual_scene"],
                context_evidence,
                "vision_analyze",
                "The target semantics and success criteria are grounded in the chart context.",
                "validated semantic task frame",
            ),
            self._subgoal(
                "select_semantic_target",
                "Choose the task-relevant chart component or candidate target without final pixel coordinates.",
                ["candidate_summary", "target_semantics", "chart_state"],
                ["candidate target matches task semantics", "candidate affordance supports planned tool"],
                "locate_region" if primary_tool == "vision_brush" else primary_tool,
                "A compatible target candidate or target description is available for Stage 2 grounding.",
                "selected target semantics",
            ),
            self._subgoal(
                "execute_and_verify",
                f"Execute the planned {primary_tool} interaction after Stage 2 grounding.",
                ["selected target semantics", "grounding candidates"],
                ["post-action state diff", "verifier score", "success criteria"],
                primary_tool,
                "Verifier confirms the state change or final answer satisfies the task.",
                "verified interaction result",
            ),
        ]

    def _inspect_first_subgoals(
        self,
        *,
        task_intent: TaskIntent,
        primary_tool: str,
        context_evidence: List[str],
    ) -> List[Dict[str, Any]]:
        return [
            self._subgoal(
                "inspect_visual_scene",
                "Inspect chart layout, encodings, labels, controls, and uncertainty before acting.",
                ["screenshot", "static_chart_context", "visual_scene"],
                context_evidence + ["uncertainties are explicitly resolved or escalated"],
                "vision_analyze",
                "The agent can explain which chart region/control/mark family is relevant.",
                "inspection summary",
            ),
            self._subgoal(
                "resolve_target_or_control",
                "Resolve the semantic target/control to use in the next interaction step.",
                ["inspection summary", "candidate_summary", "target_semantics"],
                ["target/control is compatible with available tools"],
                "locate_region" if primary_tool in {"vision_brush", "hover", "click"} else primary_tool,
                "A target candidate is selected or the agent requests human feedback.",
                "target choice",
            ),
            self._subgoal(
                "act_then_check",
                f"Perform {primary_tool}, observe state diff, and stop only after evidence is sufficient.",
                ["target choice", "post-action observation"],
                ["state diff supports the intended outcome", "answer is supported when required"],
                primary_tool,
                "Verifier accepts the result or produces actionable recovery feedback.",
                "verified result or recovery hint",
            ),
        ]

    def _sequence_subgoals(
        self,
        *,
        task_intent: TaskIntent,
        actions: List[str],
        design: Dict[str, Any],
        context_evidence: List[str],
    ) -> List[Dict[str, Any]]:
        subgoals = [
            self._subgoal(
                "establish_long_horizon_context",
                "Confirm task order, required evidence, static chart context, and stopping condition.",
                ["task_intent", "design_space", "static_chart_context", "visual_scene"],
                context_evidence + list(design.get("required_evidence") or []),
                "vision_analyze",
                "The ordered subgoals and verification evidence are explicit before interaction.",
                "ordered execution frame",
            )
        ]
        for index, action in enumerate(actions, start=1):
            subgoals.append(
                self._subgoal(
                    f"step_{index}_{action}",
                    f"Complete interaction step {index} with {action} while preserving the global task goal.",
                    ["ordered execution frame", "candidate_summary", "latest state"],
                    [
                        "semantic target matches the current subgoal",
                        "post-action state diff is checked before continuing",
                    ],
                    action,
                    "The verifier or state observer confirms this subgoal is complete before the next step.",
                    f"completed subgoal {index}",
                )
            )
        subgoals.append(
            self._subgoal(
                "final_answer_or_stop",
                "Stop only when all subgoals are supported by verifier evidence and any required answer is ready.",
                ["completed subgoals", "verification", "state_diff"],
                ["final answer satisfies output requirements", "no pending required evidence"],
                "stop",
                "Trace contains successful final verification.",
                "successful trace",
            )
        )
        return subgoals

    def _subgoal(
        self,
        subgoal_id: str,
        goal: str,
        inputs: List[str],
        expected_evidence: List[str],
        recommended_tool: str,
        verification: str,
        output: str,
    ) -> Dict[str, Any]:
        return {
            "id": subgoal_id,
            "goal": goal,
            "inputs": list(inputs),
            "expected_evidence": [str(item) for item in expected_evidence if str(item)],
            "recommended_tool": recommended_tool,
            "verification": verification,
            "output": output,
        }

    def _steps_from_subgoals(self, subgoals: List[Dict[str, Any]]) -> List[str]:
        return [str(item.get("goal") or item.get("id") or "") for item in subgoals if item]

    def _tools_from_subgoals(self, subgoals: List[Dict[str, Any]]) -> List[str]:
        tools: list[str] = []
        for item in subgoals:
            tool = str(item.get("recommended_tool") or "")
            if tool and tool not in tools:
                tools.append(tool)
        return tools

    def _fallbacks(self, candidate_summary: Dict[str, Any], recovery_hints: Dict[str, Any]) -> List[Dict[str, Any]]:
        fallbacks: list[dict[str, Any]] = []
        if int(candidate_summary.get("total") or 0) == 0:
            fallbacks.append(
                {
                    "condition": "No compatible target candidate is available.",
                    "strategy": "Run inspection, rebuild candidates from chart evidence, or ask human to confirm the target semantics.",
                    "retry_scope": "observer_or_stage1",
                }
            )
        if recovery_hints:
            fallbacks.append(
                {
                    "condition": "Verifier or recovery hints report a previous failure.",
                    "strategy": "Use recovery hints to revise the next subgoal, tool choice, or target semantics before retrying.",
                    "retry_scope": str(recovery_hints.get("retry_scope") or "policy"),
                }
            )
        fallbacks.append(
            {
                "condition": "Verifier score is low or repeated failures occur.",
                "strategy": "Ask human for plan/target feedback or revisit Stage 1 if the high-level goal is wrong.",
                "retry_scope": "ask_human_or_stage1",
            }
        )
        return fallbacks

    def _context_evidence(
        self,
        chart_context: Dict[str, Any],
        visual_scene: Dict[str, Any],
        candidate_summary: Dict[str, Any],
    ) -> List[str]:
        evidence: list[str] = []
        chart_type = str(chart_context.get("chart_type") or visual_scene.get("chart_genre") or "")
        if chart_type and chart_type != "unknown":
            evidence.append(f"chart type/genre is {chart_type}")
        render_type = str(chart_context.get("render_type") or "")
        if render_type and render_type != "unknown":
            evidence.append(f"render type is {render_type}")
        if chart_context.get("axes"):
            evidence.append("axes are available in static context")
        if chart_context.get("legends"):
            evidence.append("legend information is available")
        if chart_context.get("controls"):
            evidence.append("controls are available")
        if chart_context.get("panels"):
            evidence.append("panel structure is available")
        total = int(candidate_summary.get("total") or 0)
        evidence.append(f"{total} grounding candidates are available")
        for skill in visual_scene.get("recommended_skills") or []:
            evidence.append(f"visual scene recommends {skill}")
        return evidence

    def _planner_input_summary(
        self,
        chart_context: Dict[str, Any],
        visual_scene: Dict[str, Any],
        candidate_summary: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "chart_type": chart_context.get("chart_type") or visual_scene.get("chart_genre") or "unknown",
            "render_type": chart_context.get("render_type", "unknown"),
            "candidate_total": int(candidate_summary.get("total") or 0),
            "visual_scene_confidence": visual_scene.get("confidence", 0.0),
            "recommended_skills": list(visual_scene.get("recommended_skills") or []),
        }

    def _clean_dict_list(self, values: Any) -> List[Dict[str, Any]]:
        if not isinstance(values, list):
            return []
        result: list[dict[str, Any]] = []
        for value in values:
            if isinstance(value, dict):
                result.append(dict(value))
            else:
                result.append({"goal": str(value)})
        return result

    def _tool_from_intent(self, task_intent: TaskIntent) -> str:
        for skill in task_intent.allowed_skills:
            if skill != "stop":
                return skill
        return "vision_analyze"

    def _sequence_actions(self, sequence: List[Dict[str, Any]], *, fallback_tool: str) -> List[str]:
        mapping = {
            "filter": "click",
            "click": "click",
            "hover": "hover",
            "brush": "vision_brush",
            "zoom": "zoom",
            "pan": "pan",
            "scroll": "scroll",
        }
        actions: list[str] = []
        for item in sequence:
            action = mapping.get(str(item.get("action") or ""))
            if action and (not actions or actions[-1] != action):
                actions.append(action)
        if not actions and fallback_tool:
            actions.append(fallback_tool)
        return actions

    def _success_criteria(self, task_intent: TaskIntent) -> List[str]:
        criteria = [f"success_type={task_intent.success_type}"]
        if task_intent.target_hints:
            criteria.append("target semantics match the selected candidate")
        if task_intent.output_requirements:
            criteria.append("final output satisfies output requirements")
        return criteria

    def _risk(self, candidate_summary: Dict[str, Any]) -> str:
        total = int(candidate_summary.get("total") or 0)
        if total == 0:
            return "No candidates were generated; likely requires re-observation."
        if total <= 1:
            return "Candidate evidence is sparse; verification is important."
        return "Wrong candidate selection remains possible; verifier must check state."

    def _confidence(self, chart_context: Dict[str, Any], candidate_summary: Dict[str, Any]) -> float:
        confidence = 0.45
        if chart_context.get("chart_type") and chart_context.get("chart_type") != "unknown":
            confidence += 0.15
        if int(candidate_summary.get("total") or 0) > 0:
            confidence += 0.15
        if int(candidate_summary.get("total") or 0) > 3:
            confidence += 0.05
        return min(0.9, confidence)


__all__ = ["MultiPlanGenerator", "PlanGeneratorCallable"]
