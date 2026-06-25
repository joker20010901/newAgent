"""
Phase 2 RL-ready 最小 environment 骨架。
"""
from typing import Any, Dict, Optional
from uuid import uuid4

from newAgent.src.agent.planner import planner
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.rl.reward import RewardModel
from newAgent.src.interaction import SingleInteractionAgentRunner
from newAgent.src.rl.schema import Action, EpisodeRecord, Observation, Result, SkillAction, TaskSpec, Transition, is_meta_action
from newAgent.src.runtime import RuntimeBackend, apply_backend_capabilities, backend_from_browser
from newAgent.src.tasks import classify_task_spec
from newAgent.src.utils.logger import logger
from newAgent.src.verification import PolicyVerifier


class ChartEnv:
    """复用当前 planner 的最小环境封装。"""

    def __init__(
        self,
        browser: Optional[BrowserManager] = None,
        max_steps: int = 8,
        runtime_backend: Optional[RuntimeBackend] = None,
        single_runner: Optional[SingleInteractionAgentRunner] = None,
        use_single_runner: bool = True,
    ):
        self.runtime_backend = runtime_backend or backend_from_browser(browser)
        self.browser = self.runtime_backend.browser if self.runtime_backend else browser
        self.reward_model = RewardModel()
        self.policy_verifier = PolicyVerifier()
        self.single_runner = single_runner
        self.use_single_runner = use_single_runner
        self.max_steps = max_steps
        self.task: Optional[str] = None
        self.task_spec: Optional[TaskSpec] = None
        self.rollout_id: Optional[str] = None
        self.attempt_id: Optional[str] = None
        self.episode_id: Optional[str] = None
        self.step_index = 0
        self.history: list[Dict[str, Any]] = []
        self.current_state = None
        self.analysis: Optional[Dict[str, Any]] = None
        self.decision: Optional[Dict[str, Any]] = None
        self.planned_steps: list[Dict[str, Any]] = []
        self.steps: list[Dict[str, Any]] = []
        self.trajectory: list[Transition] = []

    def attach_browser(self, browser: BrowserManager) -> None:
        self.runtime_backend = backend_from_browser(browser)
        self.browser = self.runtime_backend.browser if self.runtime_backend else browser

    def attach_runtime_backend(self, runtime_backend: RuntimeBackend) -> None:
        self.runtime_backend = runtime_backend
        self.browser = runtime_backend.browser

    def _require_ready(self) -> None:
        if self.runtime_backend is None:
            raise RuntimeError("RuntimeBackend not attached")
        if not self.task:
            raise RuntimeError("Task not initialized; call reset() first")

    def _episode_summary(self, verification: Dict[str, Any], done_reason: str) -> EpisodeRecord:
        return EpisodeRecord(
            episode_id=self.episode_id or str(uuid4()),
            task_id=self.task_spec.task_id if self.task_spec else (self.task or ""),
            task_spec=self.task_spec,
            transitions=list(self.trajectory),
            final_verification=verification,
            success=verification.get("status") == "success",
            total_reward=sum(float(item.reward or 0.0) for item in self.trajectory),
            source="policy",
            metadata={
                "done_reason": done_reason,
                "rollout_id": self.rollout_id,
                "attempt_id": self.attempt_id,
            },
        )

    def _transition(
        self,
        *,
        action: Action,
        result: Result,
        next_state,
        reward: float,
        done: bool,
        verification: Optional[Dict[str, Any]],
        done_reason: Optional[str],
    ) -> Transition:
        observation = planner.build_observation(
            self.current_state,
            self.analysis,
            task_spec=self.task_spec,
            step_index=max(self.step_index - 1, 0),
        )
        next_observation = planner.build_observation(
            next_state,
            self.analysis,
            task_spec=self.task_spec,
            step_index=self.step_index,
        )
        return Transition(
            episode_id=self.episode_id or str(uuid4()),
            task_id=self.task_spec.task_id if self.task_spec else (self.task or ""),
            step_index=self.step_index,
            observation=observation,
            action=action,
            result=result,
            next_observation=next_observation,
            reward=reward,
            done=done,
            verification=verification,
            metadata={
                "done_reason": done_reason,
                "rollout_id": self.rollout_id,
                "attempt_id": self.attempt_id,
            },
        )

    def _policy_done_reason(
        self,
        action: SkillAction,
        result: Dict[str, Any],
        *,
        terminal: bool,
        terminal_reason: Optional[str],
        auto_finish: bool,
        finish_on_success: bool,
    ) -> Optional[str]:
        if auto_finish:
            if action.skill == "stop":
                return "stop"
            if is_meta_action(action.skill):
                return "meta_action"
            if finish_on_success and result.get("success"):
                return "success"
        if terminal:
            return terminal_reason or "terminal"
        if self.step_index >= self.max_steps:
            return "max_steps"
        return None

    def _terminalize(
        self,
        final_state,
        done_reason: str,
        action: Action,
        result: Result,
        verification_override: Optional[Dict[str, Any]] = None,
    ) -> Transition:
        verification = verification_override or planner.verify_result(
            self.task,
            self.current_state,
            self.analysis or {"result": {"success": False, "result": {}}},
            self.steps,
            self.results,
            final_state=final_state,
        )
        reward = self.reward_model.compute(verification)
        transition = self._transition(
            action=action,
            result=result,
            next_state=final_state,
            reward=reward,
            done=True,
            verification=verification,
            done_reason=done_reason,
        )
        self.trajectory.append(transition)
        self.history.append({
            "steps": self.steps,
            "verification": verification,
            "reward": reward,
        })
        logger.emit_training_reward(
            reward,
            attributes={
                "newagent.phase": "terminal_reward",
                "newagent.task_id": transition.task_id,
                "newagent.status": verification.get("status", "unknown"),
            },
        )
        logger.emit_training_object(
            "env.terminal_transition",
            transition.to_dict(),
            attributes={"newagent.phase": "terminal_step", "newagent.task_id": transition.task_id},
        )
        logger.log_rl_transition(transition)
        episode_record = self._episode_summary(verification, done_reason)
        logger.emit_training_object(
            "env.episode_summary",
            episode_record.to_dict(),
            attributes={"newagent.phase": "episode_summary", "newagent.task_id": transition.task_id},
        )
        logger.log_rl_episode(episode_record)
        self.current_state = final_state
        return transition

    def policy_step(
        self,
        raw_policy_response: Optional[Any] = None,
        terminal: bool = False,
        terminal_reason: Optional[str] = None,
        auto_finish: bool = False,
        finish_on_success: bool = False,
    ) -> Dict[str, Any]:
        """Run one policy-protocol step: prompt -> parse -> execute/meta-handle -> transition."""
        self._require_ready()
        if self.task_spec is None:
            raise RuntimeError("TaskSpec not initialized; call reset() first")

        if self.use_single_runner:
            return self._single_runner_policy_step(
                raw_policy_response=raw_policy_response,
                terminal=terminal,
                terminal_reason=terminal_reason,
                auto_finish=auto_finish,
                finish_on_success=finish_on_success,
            )

        policy_step_index = self.step_index
        policy_payload = planner.decide_policy_action(
            self.current_state,
            self.analysis,
            task_spec=self.task_spec,
            history=self.history,
            step_index=policy_step_index,
            raw_policy_response=raw_policy_response,
        )
        skill_action = policy_payload["action"]
        action_step = skill_action.to_step()

        self.step_index += 1
        action_model = Action.from_step(action_step)
        raw_result = self.runtime_backend.execute_policy_action(planner, skill_action, task_id=self.task)
        result_model = Result.from_result(raw_result)
        self.results.append(raw_result)
        self.steps.append(action_step)

        final_state = (
            self.current_state
            if policy_payload.get("is_meta_action")
            else self.runtime_backend.build_state(planner, self.task, history=self.history)
        )
        done_reason = self._policy_done_reason(
            skill_action,
            raw_result,
            terminal=terminal,
            terminal_reason=terminal_reason,
            auto_finish=auto_finish,
            finish_on_success=finish_on_success,
        )
        verification = self.policy_verifier.verify(
            task_spec=self.task_spec,
            action=skill_action,
            result=raw_result,
            step_index=self.step_index,
        ).to_dict()
        step_reward = self.reward_model.compute(verification)
        logger.emit_training_object(
            "policy.verification",
            verification,
            attributes={
                "newagent.phase": "policy_verification",
                "newagent.task_id": self.task_spec.task_id,
                "newagent.skill": skill_action.skill,
                "newagent.status": verification.get("status", "unknown"),
            },
        )
        if done_reason:
            transition = self._terminalize(
                final_state,
                done_reason,
                action=action_model,
                result=result_model,
                verification_override=verification,
            )
            payload = transition.to_dict()
            payload["policy"] = {
                "prompt": policy_payload["prompt"],
                "raw_response": policy_payload["raw_response"],
                "skill_action": skill_action.to_dict(),
                "is_meta_action": policy_payload["is_meta_action"],
            }
            return payload

        transition = self._transition(
            action=action_model,
            result=result_model,
            next_state=final_state,
            reward=step_reward,
            done=False,
            verification=verification,
            done_reason=None,
        )
        self.trajectory.append(transition)
        self.history.append({
            "step_index": self.step_index,
            "action": action_step,
            "result": raw_result,
            "verification": verification,
            "reward": step_reward,
            "done": False,
        })
        logger.emit_training_reward(
            step_reward,
            attributes={
                "newagent.phase": "policy_step_reward",
                "newagent.task_id": transition.task_id,
                "newagent.status": verification.get("status", "unknown"),
                "newagent.skill": skill_action.skill,
            },
        )
        logger.log_rl_transition(transition)
        payload = transition.to_dict()
        payload["policy"] = {
            "prompt": policy_payload["prompt"],
            "raw_response": policy_payload["raw_response"],
            "skill_action": skill_action.to_dict(),
            "is_meta_action": policy_payload["is_meta_action"],
        }
        logger.emit_training_object(
            "env.policy_step",
            payload,
            attributes={
                "newagent.phase": "policy_step",
                "newagent.task_id": transition.task_id,
                "newagent.skill": skill_action.skill,
            },
        )
        self.current_state = final_state
        return payload

    def _single_runner_policy_step(
        self,
        *,
        raw_policy_response: Optional[Any],
        terminal: bool,
        terminal_reason: Optional[str],
        auto_finish: bool,
        finish_on_success: bool,
    ) -> Dict[str, Any]:
        runner = self._single_runner()
        policy_step_index = self.step_index
        state_arg = None if isinstance(self.current_state, dict) else self.current_state
        observation_arg = self.current_state if isinstance(self.current_state, dict) else None
        result = runner.run_step(
            self.task_spec,
            state=state_arg,
            observation=observation_arg,
            raw_policy_response=raw_policy_response,
            history=self.history,
            step_index=policy_step_index,
            episode_id=self.episode_id,
            browser=self.browser,
        )
        action = SkillAction.from_dict(result["action"])
        execution_result = dict(result.get("execution_result") or {})
        self.step_index += 1
        self.steps.append(action.to_step())
        self.results.append(execution_result)

        done_reason = self._policy_done_reason(
            action,
            execution_result,
            terminal=terminal,
            terminal_reason=terminal_reason,
            auto_finish=auto_finish,
            finish_on_success=finish_on_success,
        )
        done = bool(done_reason)
        transition = self._transition_from_single_runner_result(
            result,
            action=action,
            done=done,
            done_reason=done_reason,
        )
        self.trajectory.append(transition)
        self.history.append(
            {
                "step_index": policy_step_index,
                "action": action.to_step(),
                "result": execution_result,
                "verification": result["verification"],
                "reward": result["reward"],
                "recovery": result["recovery"],
                "failure_type": result["recovery"].get("failure_type", ""),
                "done": done,
            }
        )
        self.current_state = result["next_observation"]
        self.analysis = dict(result["next_observation"].get("analysis") or {})

        logger.emit_training_reward(
            float(result["reward"] or 0.0),
            attributes={
                "newagent.phase": "policy_step_reward",
                "newagent.task_id": transition.task_id,
                "newagent.status": (transition.verification or {}).get("status", "unknown"),
                "newagent.skill": action.skill,
            },
        )
        logger.log_rl_transition(transition)
        payload = transition.to_dict()
        payload["policy"] = {
            "prompt": result["policy"]["prompt"],
            "raw_response": result["policy"]["raw_response"],
            "skill_action": action.to_dict(),
            "is_meta_action": is_meta_action(action.skill),
        }
        payload["open_trace"] = result["trace_step"]
        event_name = "env.terminal_transition" if done else "env.policy_step"
        logger.emit_training_object(
            event_name,
            payload,
            attributes={
                "newagent.phase": "terminal_step" if done else "policy_step",
                "newagent.task_id": transition.task_id,
                "newagent.skill": action.skill,
            },
        )
        if done:
            episode_record = self._episode_summary(result["verification"], done_reason or "terminal")
            logger.emit_training_object(
                "env.episode_summary",
                episode_record.to_dict(),
                attributes={"newagent.phase": "episode_summary", "newagent.task_id": transition.task_id},
            )
            logger.log_rl_episode(episode_record)
        return payload

    def _single_runner(self) -> SingleInteractionAgentRunner:
        if self.single_runner is None:
            self.single_runner = SingleInteractionAgentRunner(
                runtime_backend=self.runtime_backend,
                planner=planner,
                browser=self.browser,
                reward_model=self.reward_model,
                verifier=self.policy_verifier,
            )
        return self.single_runner

    def _transition_from_single_runner_result(
        self,
        result: Dict[str, Any],
        *,
        action: SkillAction,
        done: bool,
        done_reason: Optional[str],
    ) -> Transition:
        return Transition(
            episode_id=result.get("episode_id") or self.episode_id or str(uuid4()),
            task_id=result.get("task_intent", {}).get("task_id") or (self.task_spec.task_id if self.task_spec else ""),
            step_index=int(result.get("trace_step", {}).get("step_index", result.get("observation", {}).get("step_index", 0)) or 0),
            observation=self._observation_from_payload(result.get("observation") or {}),
            action=Action.from_step(action.to_step()),
            result=Result.from_result(result.get("execution_result") or {}),
            next_observation=self._observation_from_payload(result.get("next_observation") or {}),
            reward=float(result.get("reward") or 0.0),
            done=done,
            verification=dict(result.get("verification") or {}),
            metadata={
                "done_reason": done_reason,
                "rollout_id": self.rollout_id,
                "attempt_id": self.attempt_id,
                "source": "single_interaction_runner",
                "state_diff": result.get("state_diff") or {},
                "recovery": result.get("recovery") or {},
                "failure_type": (result.get("recovery") or {}).get("failure_type", ""),
                "retry_scope": (result.get("recovery") or {}).get("retry_scope", ""),
                "resolved_action": result.get("resolved_action") or {},
                "open_trace_step": result.get("trace_step") or {},
            },
        )

    def _observation_from_payload(self, payload: Dict[str, Any]) -> Observation:
        payload = dict(payload or {})
        return Observation(
            task=str(payload.get("task") or self.task or ""),
            screenshot_path=str(payload.get("screenshot_path") or ""),
            dom_hint=str(payload.get("dom_hint") or ""),
            task_id=str(payload.get("task_id") or (self.task_spec.task_id if self.task_spec else "")),
            instruction=str(payload.get("instruction") or self.task or ""),
            viewport=dict(payload.get("viewport") or {}),
            probe_data=dict(payload.get("probe_data") or {}),
            analysis=dict(payload.get("analysis") or {}),
            step_index=int(payload.get("step_index") or 0),
            history_summary=dict(payload.get("history_summary") or {}),
            task_level=str(payload.get("task_level") or "unknown"),
            interaction_forms=list(payload.get("interaction_forms") or []),
            allowed_skills=list(payload.get("allowed_skills") or []),
            page_memory=dict(payload.get("page_memory") or {}) if payload.get("page_memory") is not None else None,
            surface_memory=dict(payload.get("surface_memory") or {}) if payload.get("surface_memory") is not None else None,
            grounded_target=dict(payload.get("grounded_target") or {}) if payload.get("grounded_target") is not None else None,
            task_intent=dict(payload.get("task_intent") or {}) if payload.get("task_intent") is not None else None,
            chart_state=dict(payload.get("chart_state") or {}) if payload.get("chart_state") is not None else None,
            grounding_candidates=list(payload.get("grounding_candidates") or []),
            last_verification=dict(payload.get("last_verification") or {}) if payload.get("last_verification") is not None else None,
            recovery_hints=dict(payload.get("recovery_hints") or {}) if payload.get("recovery_hints") is not None else None,
        )

    def policy_rollout(
        self,
        raw_policy_responses: Optional[Any] = None,
        *,
        max_steps: Optional[int] = None,
        finish_on_success: bool = False,
        return_steps: bool = False,
    ) -> Dict[str, Any]:
        """Run policy steps until stop/meta-action/success/max_steps produces a terminal transition."""
        if raw_policy_responses is None:
            responses: list[Any] = []
        elif isinstance(raw_policy_responses, (list, tuple)):
            responses = list(raw_policy_responses)
        else:
            responses = [raw_policy_responses]

        limit = max(1, int(max_steps or self.max_steps))
        last_payload: Dict[str, Any] = {}
        step_payloads: list[Dict[str, Any]] = []
        for index in range(limit):
            raw_response = responses[index] if index < len(responses) else None
            last_payload = self.policy_step(
                raw_policy_response=raw_response,
                terminal=index == limit - 1,
                terminal_reason="max_steps" if index == limit - 1 else None,
                auto_finish=True,
                finish_on_success=finish_on_success,
            )
            step_payloads.append(last_payload)
            if last_payload.get("done"):
                if return_steps:
                    last_payload = dict(last_payload)
                    last_payload["policy_steps"] = list(step_payloads)
                return last_payload
        if return_steps:
            last_payload = dict(last_payload)
            last_payload["policy_steps"] = list(step_payloads)
        return last_payload

    def reset(self, task: Any) -> Dict[str, Any]:
        if self.runtime_backend is None:
            raise RuntimeError("RuntimeBackend not attached")

        self.task_spec = apply_backend_capabilities(classify_task_spec(task), self.runtime_backend)
        self.task = self.task_spec.instruction
        self.rollout_id = str(uuid4())
        self.attempt_id = str(uuid4())
        self.episode_id = str(uuid4())
        self.step_index = 0
        self.history = []
        self.analysis = None
        self.decision = None
        self.planned_steps = []
        self.steps = []
        self.results = []
        self.trajectory = []
        self.current_state = self.runtime_backend.build_state(planner, self.task, history=self.history)
        self.analysis = self.runtime_backend.analyze_state(planner, self.task, self.current_state)
        self.decision = self.runtime_backend.decide_next_action(planner, self.task, self.current_state, self.analysis)
        self.planned_steps = list(self.decision.get("steps", []))
        self.steps = []
        observation = planner.build_observation(self.current_state, self.analysis, task_spec=self.task_spec, step_index=0)
        logger.emit_training_object(
            "env.reset",
            {
                "task_spec": self.task_spec.to_dict(),
                "observation": observation.to_dict(),
                "decision": self.decision,
                "planned_steps": self.planned_steps,
            },
            attributes={"newagent.phase": "reset", "newagent.task_id": self.task_spec.task_id},
        )
        return {
            "task": self.task,
            "task_spec": self.task_spec,
            "rollout_id": self.rollout_id,
            "attempt_id": self.attempt_id,
            "episode_id": self.episode_id,
            "state": self.current_state,
            "observation": observation.to_dict(),
            "analysis": self.analysis,
            "decision": self.decision,
            "planned_steps": self.planned_steps,
        }

    def step(self, action: Optional[Dict[str, Any]] = None, terminal: bool = False) -> Dict[str, Any] | Transition:
        self._require_ready()

        if action is None:
            run = self.runtime_backend.run_layered_task(planner, self.task, task_id=self.task, history=self.history)
            verification = run.get("verification", {"status": "fail", "score": 0.0})
            reward = self.reward_model.compute(verification)
            done = bool(run.get("analysis_only")) or verification.get("status") == "success"
            self.history.append({
                "steps": run.get("steps", []),
                "verification": verification,
                "reward": reward,
            })
            logger.emit_training_reward(
                reward,
                attributes={
                    "newagent.phase": "fallback_reward",
                    "newagent.task_id": self.task_spec.task_id if self.task_spec else self.task,
                    "newagent.status": verification.get("status", "unknown"),
                },
            )
            return {
                "run": run,
                "reward": reward,
                "done": done,
                "verification": verification,
            }

        self.step_index += 1
        action_model = Action.from_step(action)
        raw_result = self.runtime_backend.execute_step(planner, action, task_id=self.task)
        result_model = Result.from_result(raw_result)
        self.results.append(raw_result)
        self.steps.append(action)

        final_state = self.runtime_backend.build_state(planner, self.task, history=self.history)
        should_finish = terminal or self.step_index >= self.max_steps
        if should_finish:
            done_reason = "terminal" if terminal else "max_steps"
            return self._terminalize(final_state, done_reason, action=action_model, result=result_model).to_dict()

        transition = self._transition(
            action=action_model,
            result=result_model,
            next_state=final_state,
            reward=0.0,
            done=False,
            verification=None,
            done_reason=None,
        )
        self.trajectory.append(transition)
        logger.log_rl_transition(transition)
        logger.emit_training_object(
            "env.step",
            transition.to_dict(),
            attributes={"newagent.phase": "step", "newagent.task_id": transition.task_id},
        )
        self.current_state = final_state
        return transition.to_dict()
