"""Agent Lightning integration agent."""

from __future__ import annotations

from typing import Any, Callable, Optional

try:
    from agentlightning.litagent import LitAgent
    from agentlightning.types import NamedResources, Rollout, RolloutRawResult
except ImportError:  # pragma: no cover - optional dependency
    class LitAgent:  # type: ignore
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, *args, **kwargs):
            pass

    NamedResources = dict  # type: ignore
    Rollout = Any  # type: ignore
    RolloutRawResult = Any  # type: ignore

from newAgent.src.rl.env import ChartEnv
from newAgent.src.rl.schema import TaskSpec
from newAgent.src.agent.planner import planner
from newAgent.src.interaction import SingleInteractionAgentRunner
from newAgent.src.tasks import classify_task_spec


class NewAgentLitAgent(LitAgent[TaskSpec]):
    """Wrap the existing newAgent runtime as an Agent Lightning LitAgent."""

    def __init__(
        self,
        browser_factory: Callable[[], Any],
        max_steps: int = 8,
        policy_mode: bool = False,
        single_policy_mode: bool = False,
        single_runner_factory: Optional[Callable[[ChartEnv], SingleInteractionAgentRunner]] = None,
    ):
        super().__init__()
        self.browser_factory = browser_factory
        self.max_steps = max_steps
        self.policy_mode = policy_mode
        self.single_policy_mode = single_policy_mode
        self.single_runner_factory = single_runner_factory
        self._env: Optional[ChartEnv] = None

    def _ensure_env(self) -> ChartEnv:
        if self._env is None:
            self._env = ChartEnv(self.browser_factory(), max_steps=self.max_steps)
        return self._env

    def rollout(self, task: TaskSpec, resources: NamedResources, rollout: Rollout) -> RolloutRawResult:
        env = self._ensure_env()
        if env.browser is None:
            env.attach_browser(self.browser_factory())

        env.rollout_id = getattr(rollout, "rollout_id", None)
        env.attempt_id = getattr(getattr(rollout, "attempt", None), "attempt_id", None)

        if self.single_policy_mode:
            return self._single_policy_rollout(env, task, rollout)

        reset_payload = env.reset(task)
        if self.policy_mode:
            if hasattr(env, "policy_rollout"):
                result = env.policy_rollout(max_steps=self.max_steps)
            else:
                result = env.policy_step(terminal=True)
            if isinstance(result, dict) and "reward" in result:
                return float(result["reward"])
            return 0.0

        planned_steps = list(reset_payload.get("planned_steps") or getattr(env, "planned_steps", []))

        if planned_steps:
            last_result: dict[str, Any] | None = None
            for idx, step in enumerate(planned_steps):
                is_terminal = idx == len(planned_steps) - 1
                last_result = env.step(step, terminal=is_terminal)
            if isinstance(last_result, dict) and "reward" in last_result:
                return float(last_result["reward"])
            return 0.0

        result = env.step()
        if isinstance(result, dict) and "reward" in result:
            return float(result["reward"])
        return 0.0

    def _single_policy_rollout(self, env: ChartEnv, task: TaskSpec, rollout: Rollout) -> RolloutRawResult:
        """Run the finalized one-agent framework inside an Agent Lightning rollout."""
        task_spec = classify_task_spec(task)
        history: list[dict[str, Any]] = []
        state = env.runtime_backend.build_state(planner, task_spec.instruction, history=history)

        def execute_action(action, context=None):
            return env.runtime_backend.execute_policy_action(planner, action, task_id=task_spec.task_id)

        runner = (
            self.single_runner_factory(env)
            if self.single_runner_factory is not None
            else SingleInteractionAgentRunner(
                executor=execute_action,
                browser=env.browser,
            )
        )
        if hasattr(runner, "run_episode"):
            payload = runner.run_episode(
                task_spec,
                initial_state=state,
                history=history,
                episode_id=getattr(rollout, "rollout_id", None),
                max_steps=self.max_steps,
                browser=env.browser,
            )
            return float(payload.get("total_reward", 0.0) or 0.0)
        payload = runner.run_step(
            task_spec,
            state=state,
            history=history,
            episode_id=getattr(rollout, "rollout_id", None),
            step_index=0,
            browser=env.browser,
        )
        return float(payload.get("reward", 0.0) or 0.0)

    async def rollout_async(self, task: TaskSpec, resources: NamedResources, rollout: Rollout) -> RolloutRawResult:
        return self.rollout(task, resources, rollout)


__all__ = ["NewAgentLitAgent"]
