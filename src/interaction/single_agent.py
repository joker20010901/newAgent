"""Runnable one-agent pipeline for interactive chart tasks."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional, Sequence
from uuid import uuid4

from newAgent.src.interaction.candidate_builder import CandidateBuilder
from newAgent.src.interaction.chart_state_parser import ChartStateParser
from newAgent.src.interaction.context_compressor import compact_policy_history
from newAgent.src.interaction.executor import ExecutorCallable, InteractionExecutor
from newAgent.src.interaction.feedback_gate import FeedbackGate
from newAgent.src.interaction.framework_contract import design_space, framework_contract, training_boundary
from newAgent.src.interaction.grounded_action_refiner import GroundedActionRefiner
from newAgent.src.interaction.grounding_tools import GroundingTools
from newAgent.src.interaction.human_plan_selector import HumanPlanSelector
from newAgent.src.interaction.interaction_brief import InteractionBriefBuilder
from newAgent.src.interaction.models import (
    ChartState,
    HighLevelInteractionPlan,
    OpenTraceStep,
    PolicyContext,
    StaticChartContext,
    TaskIntent,
    VisualScene,
)
from newAgent.src.interaction.multi_plan_generator import MultiPlanGenerator
from newAgent.src.interaction.observation_builder import ObservationBuilder
from newAgent.src.interaction.parameter_resolver import ParameterResolver
from newAgent.src.interaction.policy_agent import InteractionPolicyAgent
from newAgent.src.interaction.recovery import RecoveryController
from newAgent.src.interaction.stage1_replan_gate import Stage1ReplanGate
from newAgent.src.interaction.state_diff import StateDiffComputer
from newAgent.src.interaction.target_selector import CandidateGroundedTargetSelector
from newAgent.src.interaction.task_intent_parser import TaskIntentParser
from newAgent.src.interaction.trace_logger import OpenTraceLogger
from newAgent.src.interaction.visual_scene_interpreter import VisualSceneInterpreter
from newAgent.src.policy import PolicyActionResolver
from newAgent.src.rl.reward import RewardModel
from newAgent.src.rl.schema import SkillAction, is_meta_action
from newAgent.src.runtime import apply_backend_capabilities
from newAgent.src.utils.logger import logger
from newAgent.src.verification import PolicyVerifier


class SingleInteractionAgentRunner:
    """End-to-end runner for the finalized one-agent framework."""

    def __init__(
        self,
        *,
        task_intent_parser: Optional[TaskIntentParser] = None,
        observation_builder: Optional[ObservationBuilder] = None,
        chart_state_parser: Optional[ChartStateParser] = None,
        candidate_builder: Optional[CandidateBuilder] = None,
        multi_plan_generator: Optional[MultiPlanGenerator] = None,
        interaction_brief_builder: Optional[InteractionBriefBuilder] = None,
        human_plan_selector: Optional[HumanPlanSelector] = None,
        target_selector: Optional[CandidateGroundedTargetSelector] = None,
        parameter_resolver: Optional[ParameterResolver] = None,
        grounding_tools: Optional[GroundingTools] = None,
        grounded_action_refiner: Optional[GroundedActionRefiner] = None,
        policy_agent: Optional[InteractionPolicyAgent] = None,
        visual_scene_interpreter: Optional[VisualSceneInterpreter] = None,
        action_resolver: Optional[PolicyActionResolver] = None,
        verifier: Optional[PolicyVerifier] = None,
        feedback_gate: Optional[FeedbackGate] = None,
        recovery_controller: Optional[RecoveryController] = None,
        stage1_replan_gate: Optional[Stage1ReplanGate] = None,
        trace_logger: Optional[OpenTraceLogger] = None,
        reward_model: Optional[RewardModel] = None,
        state_differ: Optional[StateDiffComputer] = None,
        executor: Optional[ExecutorCallable | InteractionExecutor] = None,
        runtime_backend: Optional[Any] = None,
        planner: Optional[Any] = None,
        browser: Optional[Any] = None,
    ) -> None:
        self.task_intent_parser = task_intent_parser or TaskIntentParser()
        self.observation_builder = observation_builder or ObservationBuilder()
        self.chart_state_parser = chart_state_parser or ChartStateParser()
        self.grounding_tools = grounding_tools or GroundingTools()
        self.candidate_builder = candidate_builder or CandidateBuilder(self.grounding_tools)
        self.multi_plan_generator = multi_plan_generator or MultiPlanGenerator()
        self.interaction_brief_builder = interaction_brief_builder or InteractionBriefBuilder()
        self.human_plan_selector = human_plan_selector or HumanPlanSelector(mode="auto")
        self.target_selector = target_selector or CandidateGroundedTargetSelector()
        self.grounded_action_refiner = grounded_action_refiner or GroundedActionRefiner()
        self.policy_agent = policy_agent or InteractionPolicyAgent()
        self.visual_scene_interpreter = visual_scene_interpreter or VisualSceneInterpreter()
        self.action_resolver = action_resolver or PolicyActionResolver()
        self.parameter_resolver = parameter_resolver or ParameterResolver(self.action_resolver)
        self.verifier = verifier or PolicyVerifier()
        self.feedback_gate = feedback_gate or FeedbackGate()
        self.recovery_controller = recovery_controller or RecoveryController()
        self.stage1_replan_gate = stage1_replan_gate or Stage1ReplanGate()
        self.trace_logger = trace_logger or OpenTraceLogger()
        self.reward_model = reward_model or RewardModel()
        self.state_differ = state_differ or StateDiffComputer()
        self.runtime_backend = runtime_backend
        self.planner = planner
        self.browser = browser
        self.executor = (
            executor
            if isinstance(executor, InteractionExecutor)
            else InteractionExecutor(
                executor_fn=executor,
                runtime_backend=runtime_backend,
                planner=planner,
                browser=browser,
            )
        )

    def run_step(
        self,
        task: Any,
        *,
        state: Optional[Any] = None,
        observation: Optional[Any] = None,
        next_state: Optional[Any] = None,
        next_observation: Optional[Any] = None,
        raw_policy_response: Optional[Any] = None,
        history: Optional[list[Dict[str, Any]]] = None,
        last_verification: Optional[Dict[str, Any]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
        step_index: int = 0,
        episode_id: Optional[str] = None,
        execute: bool = True,
        browser: Optional[Any] = None,
    ) -> Dict[str, Any]:
        episode_id = episode_id or str(uuid4())
        task_intent = self._parse_task_intent(task)
        task_spec = self.task_intent_parser.task_spec_from_intent(task_intent)
        built_observation = self.observation_builder.build(
            task_spec=task_spec,
            state=state,
            observation=observation,
            step_index=step_index,
            last_verification=last_verification,
            recovery_hints=recovery_hints,
        )

        chart_state = self.chart_state_parser.parse(built_observation)
        built_observation.task_intent = task_intent.to_dict()
        built_observation.chart_state = chart_state.to_dict()
        visual_scene = self.visual_scene_interpreter.interpret(
            task_intent=task_intent,
            observation=built_observation.to_dict(),
            chart_state=chart_state,
            history=compact_policy_history(history or []),
            recovery_hints=recovery_hints,
        )
        built_observation.visual_scene = visual_scene.to_dict()
        pre_context = PolicyContext(
            task_intent=task_intent,
            observation=built_observation.to_dict(),
            chart_state=chart_state,
            visual_scene=visual_scene,
            grounding_candidates=[],
            history=compact_policy_history(history or []),
            last_verification=last_verification,
            recovery_hints=recovery_hints,
        )
        plan = self.policy_agent.plan(pre_context)
        high_level_plan = self._build_high_level_interaction_plan(
            task_intent=task_intent,
            plan=plan,
        )
        static_chart_context = self._build_static_chart_context(
            chart_state=chart_state,
            observation=built_observation.to_dict(),
            visual_scene=visual_scene,
        )
        candidate_build = self.candidate_builder.build(
            task_intent,
            chart_state,
            plan=plan,
            visual_scene=visual_scene,
            recovery_hints=recovery_hints,
        )
        candidate_plans = self.multi_plan_generator.generate(
            task_intent=task_intent,
            chart_context=static_chart_context.to_dict(),
            candidate_summary=candidate_build.summary,
            visual_scene=visual_scene.to_dict(),
            primary_tool=plan.primary_skill,
            history=compact_policy_history(history or []),
            recovery_hints=recovery_hints,
        )
        interaction_brief = self.interaction_brief_builder.build(
            task_intent=task_intent,
            chart_state=chart_state,
            static_chart_context=static_chart_context,
            high_level_plan=high_level_plan,
            candidate_build=candidate_build,
            candidate_plans=candidate_plans,
        )
        selected_plan = self.human_plan_selector.select(
            candidate_plans=candidate_plans,
            interaction_brief=interaction_brief.to_dict(),
        )
        grounding_candidates = candidate_build.candidates
        built_observation.grounding_candidates = [item.to_dict() for item in grounding_candidates]
        built_observation.grounded_target = None

        context = PolicyContext(
            task_intent=task_intent,
            observation=built_observation.to_dict(),
            chart_state=chart_state,
            visual_scene=visual_scene,
            grounding_candidates=grounding_candidates,
            history=compact_policy_history(history or []),
            last_verification=last_verification,
            recovery_hints=recovery_hints,
        )
        policy_payload = self.policy_agent.decide(
            context,
            plan=plan,
            raw_policy_response=raw_policy_response,
        )
        raw_action: SkillAction = policy_payload["action"]
        target_selection = self.target_selector.select(
            action=raw_action,
            candidates=grounding_candidates,
            task_intent=task_intent,
            plan=policy_payload.get("plan"),
            chart_context=static_chart_context.to_dict(),
            recovery_hints=recovery_hints,
        )
        active_browser = browser if browser is not None else self.browser
        parameter_resolution = self.parameter_resolver.resolve(
            action=raw_action,
            target_selection=target_selection,
            candidates=grounding_candidates,
            browser=active_browser,
            recovery_hints=recovery_hints,
        )
        action: SkillAction = parameter_resolution.grounded_action
        action_resolution = parameter_resolution.action_resolution
        execution_result = self.executor.execute(
            action_resolution.action,
            context=context,
            execute=execute,
            task_id=task_spec.task_id,
            browser=active_browser,
        )
        auto_next_state = self._build_runtime_state(
            task_spec.instruction,
            history=list(history or []),
            execute=execute,
        ) if next_state is None and next_observation is None else None
        raw_next_observation_payload = self._build_next_observation_payload(
            task_spec=task_spec,
            current_observation=built_observation.to_dict(),
            next_state=next_state or auto_next_state,
            next_observation=next_observation,
            step_index=step_index,
            verification={},
            recovery={},
        )
        next_chart_state = self.chart_state_parser.parse(raw_next_observation_payload)
        raw_next_observation_payload["task_intent"] = task_intent.to_dict()
        raw_next_observation_payload["chart_state"] = next_chart_state.to_dict()
        state_diff = self.state_differ.compare(
            built_observation.to_dict(),
            raw_next_observation_payload,
        ).to_dict()
        state_diff.setdefault("metadata", {})["explicit_next_observation"] = bool(
            next_state is not None or next_observation is not None or auto_next_state is not None
        )
        verification = self.verifier.verify(
            task_spec=task_spec,
            action=action,
            result=execution_result,
            state_diff=state_diff,
            step_index=step_index,
        ).to_dict()
        reward = self.reward_model.compute(verification)
        recovery = self.recovery_controller.suggest(
            verification,
            action=action.to_dict(),
            execution_result=execution_result,
        )
        stage1_replan_judgement = self.stage1_replan_gate.judge(
            high_level_plan=high_level_plan.to_dict(),
            static_chart_context=static_chart_context.to_dict(),
            selected_plan=selected_plan.to_dict(),
            interaction_brief=interaction_brief.to_dict(),
            action=action.to_dict(),
            target_selection=target_selection.to_dict(),
            execution_result=execution_result,
            state_diff=state_diff,
            verification=verification,
            recovery=recovery,
            history=compact_policy_history(history or []),
        )
        recovery = self.stage1_replan_gate.apply_to_recovery(recovery, stage1_replan_judgement)
        feedback_gate = self.feedback_gate.decide(
            verification=verification,
            recovery=recovery,
            retry_count=step_index,
        )
        next_observation_payload = self._attach_next_observation_feedback(
            raw_next_observation_payload,
            verification=verification,
            recovery=recovery,
        )
        trace_step = OpenTraceStep(
            episode_id=episode_id,
            task_id=task_intent.task_id,
            step_index=step_index,
            task_intent=task_intent.to_dict(),
            observation=built_observation.to_dict(),
            chart_state=chart_state.to_dict(),
            visual_scene=visual_scene.to_dict(),
            grounding_candidates=[item.to_dict() for item in grounding_candidates],
            prompt=policy_payload["prompt"],
            raw_policy_response=policy_payload["raw_response"],
            action=action.to_dict(),
            high_level_interaction_plan=high_level_plan.to_dict(),
            static_chart_context=static_chart_context.to_dict(),
            interaction_brief=interaction_brief.to_dict(),
            selected_plan=selected_plan.to_dict(),
            candidate_build=candidate_build.to_dict(),
            target_selection=target_selection.to_dict(),
            parameter_resolution=parameter_resolution.to_dict(),
            resolved_action=action_resolution.to_dict(),
            execution_result=execution_result,
            next_observation=next_observation_payload,
            state_diff=state_diff,
            verification=verification,
            recovery=recovery,
            feedback_gate=feedback_gate.to_dict(),
            failure_type=str(recovery.get("failure_type") or ""),
            reward=reward,
            timestamp=time.time(),
            metadata={
                "framework": "plan_first_interaction_policy",
                "framework_stage_1": "task_guided_understanding_and_static_planning",
                "framework_stage_2": "grounded_decision_execution_and_verification",
                "trainable_module": "InteractionPolicyAgent",
                "framework_contract": framework_contract(),
                "design_space": design_space(),
                "training_boundary": training_boundary(),
                "workflow_order": [
                    "TaskIntentParser",
                    "ObservationBuilder",
                    "ChartStateParser",
                    "VisualSceneInterpreter",
                    "MultiPlanGenerator",
                    "InteractionBrief",
                    "HumanPlanSelector",
                    "InteractionPolicyAgent.plan",
                    "InteractionPolicyAgent.plan_and_skill",
                    "CandidateBuilder",
                    "InteractionPolicyAgent.decide_tool_and_target",
                    "GroundingTools",
                    "CandidateGroundedTargetSelector",
                    "ParameterResolver",
                    "Executor",
                    "PostActionObserver",
                    "VerifierCritic",
                    "RecoveryController",
                    "Stage1ReplanGate",
                    "FeedbackGate",
                ],
                "grounding_position": "after_interaction_policy_agent",
                "grounding_principle": "candidate_build_then_tool_conditioned_target_selection",
                "default_loop": "stage_2_only",
                "global_replanning_condition": "stage_1_revisited_only_for_global_replanning",
                "interaction_plan": (
                    policy_payload.get("plan").to_dict()
                    if hasattr(policy_payload.get("plan"), "to_dict")
                    else policy_payload.get("plan")
                ),
                "high_level_interaction_plan": high_level_plan.to_dict(),
                "static_chart_context": static_chart_context.to_dict(),
                "interaction_brief": interaction_brief.to_dict(),
                "selected_plan": selected_plan.to_dict(),
                "stage1_replan_gate": stage1_replan_judgement,
                "feedback_gate": feedback_gate.to_dict(),
                "grounding_order": [item.candidate_id for item in grounding_candidates],
                "candidate_build": candidate_build.to_dict(),
                "target_selection": target_selection.to_dict(),
                "parameter_resolution": parameter_resolution.to_dict(),
                "grounding_ranker": "plan_first_rule_v1",
                "candidate_builder": "candidate_builder_v1",
                "grounded_action_refinement": parameter_resolution.to_dict(),
                "raw_policy_action": raw_action.to_dict(),
                "success_strength": (verification.get("details") or {}).get("success_strength", ""),
            },
        )
        self.trace_logger.append(trace_step)
        logger.emit_training_object(
            "open_trace.step",
            trace_step.to_dict(),
            attributes={
                "newagent.phase": "open_trace",
                "newagent.task_id": task_intent.task_id,
                "newagent.skill": action.skill,
                "newagent.status": verification.get("status", "unknown"),
            },
        )
        logger.emit_training_reward(
            reward,
            attributes={
                "newagent.phase": "open_trace_reward",
                "newagent.task_id": task_intent.task_id,
                "newagent.skill": action.skill,
                "newagent.status": verification.get("status", "unknown"),
            },
        )
        return {
            "episode_id": episode_id,
            "task_intent": task_intent.to_dict(),
            "observation": built_observation.to_dict(),
            "chart_state": chart_state.to_dict(),
            "visual_scene": visual_scene.to_dict(),
            "grounding_candidates": [item.to_dict() for item in grounding_candidates],
            "interaction_brief": interaction_brief.to_dict(),
            "selected_plan": selected_plan.to_dict(),
            "candidate_build": candidate_build.to_dict(),
            "policy": policy_payload,
            "target_selection": target_selection.to_dict(),
            "parameter_resolution": parameter_resolution.to_dict(),
            "action": action.to_dict(),
            "resolved_action": action_resolution.to_dict(),
            "execution_result": execution_result,
            "next_observation": next_observation_payload,
            "state_diff": state_diff,
            "verification": verification,
            "recovery": recovery,
            "stage1_replan_gate": stage1_replan_judgement,
            "feedback_gate": feedback_gate.to_dict(),
            "reward": reward,
            "trace_step": trace_step.to_dict(),
            "high_level_interaction_plan": high_level_plan.to_dict(),
            "static_chart_context": static_chart_context.to_dict(),
        }

    def run_episode(
        self,
        task: Any,
        *,
        initial_state: Optional[Any] = None,
        initial_observation: Optional[Any] = None,
        raw_policy_responses: Optional[Sequence[Any]] = None,
        history: Optional[list[Dict[str, Any]]] = None,
        max_steps: int = 5,
        finish_on_success: bool = True,
        episode_id: Optional[str] = None,
        execute: bool = True,
        browser: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Run a multi-step task episode with verifier/recovery feedback."""
        episode_id = episode_id or str(uuid4())
        task_intent = self._parse_task_intent(task)
        task_spec = self.task_intent_parser.task_spec_from_intent(task_intent)
        active_history = list(history or [])
        state = initial_state
        observation = initial_observation
        if state is None and observation is None:
            state = self._build_runtime_state(task_spec.instruction, history=active_history, execute=execute)

        steps: list[dict[str, Any]] = []
        last_verification: Optional[Dict[str, Any]] = None
        recovery_hints: Optional[Dict[str, Any]] = None
        raw_responses = list(raw_policy_responses or [])
        done = False
        done_reason = "max_steps"

        for step_index in range(max(0, max_steps)):
            raw_response = raw_responses[step_index] if step_index < len(raw_responses) else None
            result = self.run_step(
                task,
                state=state,
                observation=observation,
                raw_policy_response=raw_response,
                history=active_history,
                last_verification=last_verification,
                recovery_hints=recovery_hints,
                step_index=step_index,
                episode_id=episode_id,
                execute=execute,
                browser=browser,
            )
            steps.append(result)
            active_history.append(
                {
                    "step_index": step_index,
                    "action": result["action"],
                    "verification": result["verification"],
                    "reward": result["reward"],
                    "recovery": result["recovery"],
                }
            )
            last_verification = result["verification"]
            recovery_hints = result["recovery"]
            state = None
            observation = result["next_observation"]

            if result["action"].get("skill") == "stop":
                done = True
                done_reason = "stop_action"
                break
            if is_meta_action(result["action"].get("skill", "")):
                done = True
                done_reason = "meta_action"
                break
            if finish_on_success and result["verification"].get("status") == "success":
                done = True
                done_reason = "verifier_success"
                break

        total_reward = sum(float(step.get("reward") or 0.0) for step in steps)
        return {
            "episode_id": episode_id,
            "task_id": task_spec.task_id,
            "task_intent": task_intent.to_dict(),
            "steps": steps,
            "transitions": [step["trace_step"] for step in steps],
            "done": done,
            "done_reason": done_reason,
            "success": bool(steps and steps[-1]["verification"].get("status") == "success"),
            "total_reward": total_reward,
            "final_verification": steps[-1]["verification"] if steps else None,
            "history": active_history,
        }

    def _build_next_observation_payload(
        self,
        *,
        task_spec: Any,
        current_observation: Dict[str, Any],
        next_state: Optional[Any],
        next_observation: Optional[Any],
        step_index: int,
        verification: Dict[str, Any],
        recovery: Dict[str, Any],
    ) -> Dict[str, Any]:
        if next_observation is not None:
            return self.observation_builder.build(
                task_spec=task_spec,
                observation=next_observation,
                step_index=step_index + 1,
                last_verification=verification,
                recovery_hints=recovery,
            ).to_dict()

        if next_state is not None:
            return self.observation_builder.build(
                task_spec=task_spec,
                state=next_state,
                step_index=step_index + 1,
                last_verification=verification,
                recovery_hints=recovery,
            ).to_dict()

        payload = dict(current_observation)
        payload["step_index"] = step_index + 1
        payload["last_verification"] = dict(verification or {})
        payload["recovery_hints"] = dict(recovery or {})
        return payload

    def _attach_next_observation_feedback(
        self,
        observation: Dict[str, Any],
        *,
        verification: Dict[str, Any],
        recovery: Dict[str, Any],
    ) -> Dict[str, Any]:
        payload = dict(observation or {})
        payload["last_verification"] = dict(verification or {})
        payload["recovery_hints"] = dict(recovery or {})
        return payload

    def _parse_task_intent(self, task: Any) -> Any:
        initial_intent = self.task_intent_parser.parse(task)
        initial_spec = self.task_intent_parser.task_spec_from_intent(initial_intent)
        constrained_spec = apply_backend_capabilities(initial_spec, self.runtime_backend)
        if constrained_spec == initial_spec:
            return initial_intent
        return self.task_intent_parser.parse(constrained_spec)

    def _build_runtime_state(
        self,
        instruction: str,
        *,
        history: list[Dict[str, Any]],
        execute: bool,
    ) -> Optional[Any]:
        if not execute or self.runtime_backend is None:
            return None
        try:
            return self.runtime_backend.build_state(self.planner, instruction, history=history)
        except Exception as exc:
            logger.warning(f"Failed to build next runtime state: {exc}")
            return None

    def _build_high_level_interaction_plan(
        self,
        *,
        task_intent: TaskIntent,
        plan: Any,
    ) -> HighLevelInteractionPlan:
        """Build the explicit Stage 1 plan artifact without final grounding parameters."""
        plan_dict = plan.to_dict() if hasattr(plan, "to_dict") else dict(plan or {})
        target_semantics = dict(plan_dict.get("target_semantics") or {})
        target_control = self._infer_target_control(target_semantics, plan_dict)
        operation = self._infer_operation(plan_dict.get("primary_skill", ""), task_intent.success_type)
        return HighLevelInteractionPlan(
            goal=task_intent.instruction,
            target_control=target_control,
            operation=operation,
            success_criteria={
                "success_type": task_intent.success_type,
                "target_hints": dict(task_intent.target_hints or {}),
                "output_requirements": dict(task_intent.output_requirements or {}),
            },
            target_semantics=target_semantics,
            primary_skill_hint=str(plan_dict.get("primary_skill") or ""),
            fallback_skill_hints=list(plan_dict.get("fallback_skills") or []),
            constraints=dict(plan_dict.get("constraints") or {}),
            rationale=str(plan_dict.get("rationale") or ""),
            metadata={
                "plan_id": plan_dict.get("plan_id", ""),
                "task_id": task_intent.task_id,
                "intent_family": task_intent.intent_family,
                "no_final_bbox_or_coordinate": True,
            },
        )

    def _build_static_chart_context(
        self,
        *,
        chart_state: ChartState,
        observation: Dict[str, Any],
        visual_scene: Optional[VisualScene],
    ) -> StaticChartContext:
        """Build the cacheable Stage 1 chart context used by the dynamic loop."""
        metadata = dict(chart_state.metadata or {})
        backend = metadata.get("backend_capabilities") if isinstance(metadata.get("backend_capabilities"), dict) else {}
        page_memory = dict(observation.get("page_memory") or {})
        surface_memory = dict(observation.get("surface_memory") or {})
        return StaticChartContext(
            chart_type=chart_state.chart_type,
            render_type=chart_state.render_type,
            chart_bbox=list(chart_state.chart_bbox) if chart_state.chart_bbox is not None else None,
            chart_library=str(metadata.get("chart_library") or metadata.get("adapter") or "unknown"),
            axes=list(chart_state.axes),
            legends=list(chart_state.legends),
            controls=list(chart_state.controls),
            panels=list(chart_state.panels),
            page_structure={
                "viewport": dict(observation.get("viewport") or {}),
                "page_memory": page_memory,
                "surface_memory": surface_memory,
            },
            visual_layout=dict(visual_scene.layout if visual_scene is not None else {}),
            backend_capabilities=dict(backend),
            metadata={
                "cached_at_stage": "stage_1",
                "dynamic_fields_excluded": [
                    "active_tooltip",
                    "brush_extent",
                    "selected_marks",
                    "hidden_series",
                    "view_state",
                    "interaction_state",
                ],
            },
        )

    def _infer_target_control(self, target_semantics: Dict[str, Any], plan_dict: Dict[str, Any]) -> str:
        if target_semantics.get("control"):
            return str(target_semantics["control"])
        if target_semantics.get("time_interval"):
            return "time_range_control"
        skill = str(plan_dict.get("primary_skill") or "")
        if skill in {"drag_control", "zoom", "pan", "scroll"}:
            return "view_control"
        if skill in {"click", "hover"}:
            return "chart_element"
        if skill == "vision_brush":
            return "chart_region"
        return "unknown"

    def _infer_operation(self, primary_skill: str, success_type: str) -> str:
        if primary_skill == "drag_control":
            return "range_or_control_adjustment"
        if primary_skill == "vision_brush":
            return "region_selection"
        if primary_skill == "hover":
            return "tooltip_or_mark_inspection"
        if primary_skill == "click":
            return "selection_or_filter_toggle"
        if primary_skill in {"zoom", "pan", "scroll"} or success_type == "view_state":
            return "view_navigation"
        if primary_skill == "vision_analyze":
            return "visual_analysis"
        return primary_skill or "unknown"

__all__ = ["SingleInteractionAgentRunner"]
