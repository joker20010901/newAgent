"""
智能体决策器
Agent的核心大脑，负责感知、推理、规划和执行
"""
from typing import Dict, List, Optional, Any
from pathlib import Path
import time

import yaml

from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.skills.registry import registry
from newAgent.src.agent.memory import memory
from newAgent.src.agent.tool_retrieval import tool_retrieval
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.probe_selector import ProbeSelector
from newAgent.src.agent.flow_state import FlowState
from newAgent.src.core.chart_utils import compute_region_iou, get_brush_feedback
from newAgent.src.utils.logger import logger
from newAgent.src.rl.schema import Observation, SkillAction, SurfaceMemory, TaskSpec, is_meta_action
from newAgent.src.perception import PageFamiliarizer
from newAgent.src.policy import build_policy_prompt, parse_policy_action, resolve_policy_action


class AgentPlanner:
    """智能体决策器"""

    def __init__(self):
        """初始化决策器"""
        self.vlm = VLMClient()
        self.registry = registry
        self.memory = memory
        self.tool_retrieval = tool_retrieval
        self.page_familiarizer = PageFamiliarizer()

        # 加载prompts（获取newAgent目录路径）
        newagent_dir = Path(__file__).parent.parent.parent
        prompts_path = newagent_dir / "config" / "prompts.yaml"
        with open(prompts_path, "r", encoding="utf-8") as f:
            self.prompts = yaml.safe_load(f)

        logger.info("AgentPlanner initialized")

    def perceive(self, screenshot_path: str, dom_hint: Optional[str] = None) -> str:
        """视觉感知阶段

        Args:
            screenshot_path: 截图路径
            dom_hint: 可选的DOM提示信息

        Returns:
            视觉理解结果（文本描述）
        """
        logger.info("Perception phase started")

        prompt = self.prompts["perception_prompt"]
        if dom_hint:
            prompt += f"\n\n[DOM Hint]: {dom_hint}"

        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}], images=[screenshot_path]
        )

        logger.info(f"Perception result: {str(response)[:100]}...")
        return response

    def reason(self, understanding: str, goal: str) -> Dict:
        """推理决策阶段

        Args:
            understanding: 视觉理解结果
            goal: 任务目标

        Returns:
            决策结果 {"skill": str, "params": Dict, "reasoning": str}
        """
        logger.info("Reasoning phase started")

        relevant_skills = self.tool_retrieval.retrieve(goal, top_k=5)
        skill_names = [name for name, _ in relevant_skills]

        skills_desc = []
        for name in skill_names:
            skill = self.registry.get(name)
            if skill:
                params_info = ""
                if hasattr(skill, "parameters_schema") and "properties" in skill.parameters_schema:
                    params = []
                    for param_name, param_def in skill.parameters_schema["properties"].items():
                        param_type = param_def.get("type", "any")
                        params.append(f"{param_name}: {param_type}")
                    params_info = f" | 参数: {', '.join(params)}"

                skills_desc.append(f"- {name}: {skill.description}{params_info}")

        skills_text = "\n".join(skills_desc)

        prompt = self.prompts["reasoning_prompt"].format(
            understanding=understanding, goal=goal, skills=skills_text
        )

        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}], response_format="json"
        )

        logger.info(f"Reasoning result: {response}")
        return response

    def plan(self, task: str, context: Optional[Dict] = None) -> List[Dict]:
        """规划阶段（多步任务）

        Args:
            task: 任务描述
            context: 上下文信息

        Returns:
            步骤列表 [{"step": int, "skill": str, "params": Dict}, ...]
        """
        logger.info(f"Planning phase started for task: {task}")

        similar_cases = self.memory.retrieve(task, top_k=3)

        all_skills = self.registry.list_all()
        skills_desc = []
        for name in all_skills:
            skill = self.registry.get(name)
            if skill:
                params_info = ""
                if hasattr(skill, "parameters_schema") and "properties" in skill.parameters_schema:
                    params = []
                    for param_name, param_def in skill.parameters_schema["properties"].items():
                        param_type = param_def.get("type", "any")
                        params.append(f"{param_name}: {param_type}")
                    params_info = f" | 参数: {', '.join(params)}"

                skills_desc.append(f"- {name}: {skill.description}{params_info}")

        skills_text = "\n".join(skills_desc)

        import json

        prompt = self.prompts["planning_prompt"].format(
            task=task,
            context=json.dumps(context or {}, ensure_ascii=False),
            experience=json.dumps(similar_cases, ensure_ascii=False),
        )
        prompt += f"\n\n**可用技能**：\n{skills_text}\n\n注意：只使用上述技能名称，坐标使用0-1000标准化系统"

        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}], response_format="json"
        )

        steps = response.get("steps", []) if isinstance(response, dict) else []
        logger.info(f"Planning result: {len(steps)} steps")
        return steps

    def _get_viewport_snapshot(self, browser: BrowserManager) -> Dict[str, Any]:
        """获取当前页面视口信息。"""
        try:
            viewport = browser.page.evaluate(
                """
                () => ({
                    width: window.innerWidth,
                    height: window.innerHeight,
                    scrollX: window.scrollX,
                    scrollY: window.scrollY
                })
                """
            )
            return viewport or {}
        except Exception as e:
            logger.warning(f"Failed to capture viewport snapshot: {e}")
            return {}

    def build_state(
        self, browser: BrowserManager, task: str, history: Optional[List[Dict[str, Any]]] = None
    ) -> FlowState:
        """构建最小 layered path 使用的状态快照。"""
        logger.info("State building phase started")

        screenshot_path = browser.screenshot()
        probe = ProbeSelector.select_probe(browser, task)
        probe_data = probe.get_data()
        dom_hint = probe.generate_hint(probe_data)

        state = FlowState(
            task=task,
            screenshot_path=screenshot_path,
            probe_data=probe_data,
            dom_hint=dom_hint,
            viewport=self._get_viewport_snapshot(browser),
            history=history or [],
            browser=browser,
        )
        logger.info("State building completed")
        logger.emit_training_object(
            "planner.build_state",
            {
                "task": task,
                "screenshot_path": state.screenshot_path,
                "dom_hint": state.dom_hint,
                "viewport": state.viewport,
            },
            attributes={"newagent.phase": "state"},
        )
        return state

    def familiarize_page(self, state: FlowState, task_spec: TaskSpec) -> Dict[str, Any]:
        """Build and cache task-aware page memory for the current state."""
        if state.page_memory:
            return dict(state.page_memory)

        page_memory = self.page_familiarizer.build(task_spec=task_spec, state=state)
        state.page_memory = page_memory.to_dict()
        logger.emit_training_object(
            "planner.page_memory",
            state.page_memory,
            attributes={
                "newagent.phase": "page_memory",
                "newagent.task_id": task_spec.task_id,
                "newagent.task_level": task_spec.task_level,
            },
        )
        return dict(state.page_memory)

    def build_observation(
        self,
        state: FlowState,
        analysis: Optional[Dict[str, Any]] = None,
        *,
        task_spec: Optional[TaskSpec] = None,
        step_index: int = 0,
    ) -> Observation:
        serialized = self.serialize_state(state, analysis)
        active_task_spec = task_spec or TaskSpec.from_input(state.task)
        page_memory = self.familiarize_page(state, active_task_spec)
        surface_type = (
            ((active_task_spec.metadata.get("runtime_backend") or {}).get("surface_type"))
            if isinstance(active_task_spec.metadata, dict)
            else None
        ) or "web"
        surface_memory = SurfaceMemory.from_page_memory(page_memory, surface_type=surface_type).to_dict()
        observation = Observation(
            task=serialized["task"],
            task_id=active_task_spec.task_id,
            instruction=active_task_spec.instruction,
            screenshot_path=serialized["screenshot_path"],
            dom_hint=serialized["dom_hint"],
            viewport=dict(serialized.get("viewport") or {}),
            probe_data=dict(serialized.get("probe_data") or {}),
            analysis={
                "decision": serialized.get("analysis_decision", ""),
                "decision_type": serialized.get("analysis_type", ""),
            },
            step_index=step_index,
            history_summary={"history_len": serialized.get("history_len", 0)},
            task_level=active_task_spec.task_level,
            interaction_forms=list(active_task_spec.interaction_forms),
            allowed_skills=list(active_task_spec.allowed_skills),
            page_memory=page_memory,
            surface_memory=surface_memory,
        )
        return observation

    def decide_policy_action(
        self,
        state: FlowState,
        analysis: Optional[Dict[str, Any]],
        *,
        task_spec: TaskSpec,
        history: Optional[List[Dict[str, Any]]] = None,
        step_index: int = 0,
        raw_policy_response: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Build a policy prompt, call/parse the policy, and return one safe action."""
        observation = self.build_observation(
            state,
            analysis,
            task_spec=task_spec,
            step_index=step_index,
        )
        prompt = build_policy_prompt(observation, history=history or [])
        logger.emit_training_object(
            "policy.request",
            {
                "task_spec": task_spec.to_dict(),
                "observation": observation.to_dict(),
                "prompt": prompt,
            },
            attributes={
                "newagent.phase": "policy_request",
                "newagent.task_id": task_spec.task_id,
                "newagent.task_level": task_spec.task_level,
            },
        )

        if raw_policy_response is None:
            raw_policy_response = self.vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[observation.screenshot_path] if observation.screenshot_path else None,
                response_format="json",
            )

        action = parse_policy_action(raw_policy_response, allowed_skills=task_spec.allowed_skills)
        logger.emit_training_object(
            "policy.response",
            {
                "raw_response": raw_policy_response,
                "skill_action": action.to_dict(),
                "is_meta_action": is_meta_action(action.skill),
            },
            attributes={
                "newagent.phase": "policy_response",
                "newagent.task_id": task_spec.task_id,
                "newagent.skill": action.skill,
            },
        )
        return {
            "observation": observation,
            "prompt": prompt,
            "raw_response": raw_policy_response,
            "action": action,
            "is_meta_action": is_meta_action(action.skill),
        }

    def execute_policy_action(
        self,
        browser: BrowserManager,
        action: SkillAction,
        *,
        task_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Execute a parsed policy action or record a meta-action without browser execution."""
        if is_meta_action(action.skill):
            result = {
                "success": False,
                "result": {
                    "meta_action": action.to_dict(),
                    "handled_without_execution": True,
                },
                "error": action.reason or f"Meta-action emitted: {action.skill}",
            }
            logger.emit_training_object(
                "policy.meta_action",
                result,
                attributes={
                    "newagent.phase": "meta_action",
                    "newagent.task_id": task_id or "",
                    "newagent.skill": action.skill,
                },
            )
            return result

        if action.skill == "stop":
            result = {
                "success": True,
                "result": {
                    "stop": True,
                    "params": dict(action.params),
                    "reason": action.reason or action.params.get("reason", ""),
                },
            }
            logger.emit_training_object(
                "policy.stop",
                result,
                attributes={
                    "newagent.phase": "stop_action",
                    "newagent.task_id": task_id or "",
                    "newagent.skill": action.skill,
                },
            )
            return result

        resolution = resolve_policy_action(action, browser=browser)
        result = self.execute_step(browser, resolution.action.to_step(), task_id=task_id)
        raw_result_payload = result.get("result")
        result_payload = dict(raw_result_payload) if isinstance(raw_result_payload, dict) else {"value": raw_result_payload}
        result_payload["policy_action_resolution"] = resolution.to_dict()
        result["result"] = result_payload
        logger.emit_training_object(
            "policy.action_resolution",
            resolution.to_dict(),
            attributes={
                "newagent.phase": "action_resolution",
                "newagent.task_id": task_id or "",
                "newagent.skill": action.skill,
            },
        )
        return result

    def serialize_state(
        self, state: FlowState, analysis: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """将运行态压缩成适合 observation / logging 的稳定结构。"""
        analysis_payload: Dict[str, Any] = {}
        if analysis:
            analysis_result = analysis.get("result", {}) or {}
            if analysis_result.get("success"):
                analysis_payload = analysis_result.get("result", {}) or {}

        return {
            "task": state.task,
            "screenshot_path": state.screenshot_path,
            "dom_hint": state.dom_hint,
            "viewport": state.viewport,
            "probe_data": state.probe_data,
            "analysis_decision": analysis_payload.get("decision", ""),
            "analysis_type": analysis_payload.get("decision_type", ""),
            "history_len": len(state.history or []),
        }

    def analyze_state(self, browser: BrowserManager, task: str, state: FlowState) -> Dict[str, Any]:
        """使用现有视觉分析技能生成结构化分析结果。"""
        logger.info("Layered analysis phase started")
        step = {
            "skill": "vision_analyze",
            "params": {"task_description": task},
            "description": f"分析当前图表并识别与任务相关的目标: {task}",
        }
        result = self.execute_step(browser, step, task_id=task, enable_self_correct=False)

        payload = {
            "step": step,
            "result": result,
            "dom_hint": state.dom_hint,
            "viewport": state.viewport,
        }
        logger.emit_training_object(
            "planner.analyze_state",
            payload,
            attributes={"newagent.phase": "analysis"},
        )
        return payload

    def decide_next_action(
        self, task: str, state: FlowState, analysis: Dict[str, Any]
    ) -> Dict[str, Any]:
        """基于 state + analysis 决定后续执行步骤。"""
        logger.info("Layered decision phase started")

        analysis_result = analysis.get("result", {})
        analysis_payload = analysis_result.get("result", {}) if analysis_result.get("success") else {}
        decision_type = analysis_payload.get("decision_type", "")

        if decision_type == "analysis":
            logger.info("Analysis-only task detected in layered path")
            decision = {
                "analysis_only": True,
                "steps": [],
                "analysis_result": analysis_result,
                "decision": analysis_payload.get("decision", ""),
            }
            logger.emit_training_object(
                "planner.decide_next_action",
                decision,
                attributes={"newagent.phase": "decision", "newagent.analysis_only": True},
            )
            return decision

        context = {
            "layered_mode": True,
            "state": {
                "dom_hint": state.dom_hint,
                "viewport": state.viewport,
            },
            "analysis": analysis_payload,
        }
        steps = self.plan(task, context=context)

        while steps and steps[0].get("skill") == "vision_analyze":
            steps = steps[1:]

        logger.info(f"Layered decision produced {len(steps)} executable steps")
        decision = {
            "analysis_only": False,
            "steps": steps,
            "analysis_result": analysis_result,
            "decision": analysis_payload.get("decision", ""),
        }
        logger.emit_training_object(
            "planner.decide_next_action",
            decision,
            attributes={"newagent.phase": "decision", "newagent.analysis_only": False},
        )
        return decision

    def verify_result(
        self,
        task: str,
        state: FlowState,
        analysis: Dict[str, Any],
        steps: List[Dict[str, Any]],
        results: List[Dict[str, Any]],
        final_state: Optional[FlowState] = None,
    ) -> Dict[str, Any]:
        """Phase 1 的最小 verifier：统一返回可评测验证结果。"""
        logger.info("Layered verification phase started")

        active_state = final_state or state

        if not results:
            return {
                "status": "fail",
                "score": 0.0,
                "details": {
                    "reason": "no_results",
                    "task": task,
                    "analysis_decision": analysis.get("result", {}).get("result", {}).get("decision", ""),
                },
            }

        brush_feedback = None
        if active_state.browser and any(step.get("skill") == "vision_brush" for step in steps):
            try:
                brush_feedback = get_brush_feedback(active_state.browser.page)
            except Exception as e:
                logger.warning(f"Failed to collect brush feedback: {e}")

        succeeded = sum(1 for result in results if result.get("success"))
        total = len(results)
        score = succeeded / total if total else 0.0

        expected_brush_region = None
        for result in reversed(results):
            if result.get("success") and isinstance(result.get("result"), dict):
                expected_brush_region = result.get("result", {}).get("region_pixel")
                if expected_brush_region:
                    break

        task_signal = None
        overlap_iou = None
        if brush_feedback is not None:
            task_signal = bool(brush_feedback.get("hasBrush"))
            if task_signal and expected_brush_region and brush_feedback.get("position"):
                overlap_iou = compute_region_iou(expected_brush_region, brush_feedback["position"])
                if overlap_iou < 0.2:
                    task_signal = False
            if task_signal and score < 1.0:
                score = max(score, 0.75)
            elif not task_signal and score == 1.0:
                score = 0.5

        if task_signal is False:
            status = "partial" if succeeded > 0 else "fail"
        elif succeeded == total:
            status = "success"
        elif succeeded > 0:
            status = "partial"
        else:
            status = "fail"

        verification = {
            "status": status,
            "score": score,
            "details": {
                "task": task,
                "total_steps": total,
                "successful_steps": succeeded,
                "dom_hint": active_state.dom_hint,
                "analysis_decision": analysis.get("result", {}).get("result", {}).get("decision", ""),
                "skills": [step.get("skill") for step in steps],
                "task_signal": task_signal,
                "brush_feedback": brush_feedback,
                "expected_brush_region": expected_brush_region,
                "overlap_iou": overlap_iou,
            },
        }
        logger.emit_training_object(
            "planner.verify_result",
            verification,
            attributes={"newagent.phase": "verification", "newagent.status": status},
        )
        return verification

    def run_layered_task(
        self,
        browser: BrowserManager,
        task: str,
        task_id: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """最小 layered path: state -> analysis -> decision -> execution -> verification。"""
        stage_trace = ["state"]
        state = self.build_state(browser, task, history=history)

        stage_trace.append("analysis")
        analysis = self.analyze_state(browser, task, state)

        stage_trace.append("decision")
        decision = self.decide_next_action(task, state, analysis)

        results = []
        if decision.get("analysis_only"):
            results = [decision.get("analysis_result", {})]
        else:
            stage_trace.append("execution")
            results = self.execute_plan(
                browser,
                decision.get("steps", []),
                task_id=task_id or task,
                prior_results=[decision.get("analysis_result", {})],
            )

        stage_trace.append("verification")
        verification = self.verify_result(task, state, analysis, decision.get("steps", []), results)

        return {
            "mode": "layered",
            "task": task,
            "state": state,
            "analysis": analysis,
            "decision": decision,
            "steps": decision.get("steps", []),
            "results": results,
            "analysis_only": decision.get("analysis_only", False),
            "verification": verification,
            "stage_trace": stage_trace,
        }

    def execute_step(
        self, browser: BrowserManager, step: Dict, task_id: str = None, enable_self_correct: bool = True
    ) -> Dict:
        """执行单个步骤

        Args:
            browser: BrowserManager实例
            step: 步骤信息
            task_id: 任务ID（用于记忆）
            enable_self_correct: 是否启用自我修正

        Returns:
            执行结果
        """
        skill_name = step.get("skill")
        params = step.get("params", {})

        logger.info(f"Executing skill: {skill_name} with params: {params}")

        skill = self.registry.get(skill_name)

        if not skill:
            logger.warning(f"Skill not found: {skill_name}, attempting to generate...")
            requirement = step.get("description", f"Execute {skill_name} with params {params}")

            if self.generate_skill(skill_name, requirement):
                skill = self.registry.get(skill_name)
                if not skill:
                    error_msg = f"Skill {skill_name} generated but failed to load"
                    logger.error(error_msg)
                    return {"success": False, "error": error_msg}
            else:
                error_msg = f"Skill not found and generation failed: {skill_name}"
                logger.error(error_msg)
                return {"success": False, "error": error_msg}

        max_attempts = 2 if enable_self_correct else 1

        for attempt in range(max_attempts):
            start_time = time.time()
            result = skill.execute(browser, params)
            duration = time.time() - start_time

            logger.log_skill_execution(skill_name, params, result, duration)
            logger.emit_training_object(
                "planner.execute_step",
                {
                    "skill": skill_name,
                    "params": params,
                    "result": result,
                    "duration": duration,
                },
                attributes={"newagent.phase": "execution", "newagent.skill": skill_name},
            )

            if result.get("success"):
                if task_id:
                    self.memory.add_experience(
                        task_id=task_id,
                        scenario="execution",
                        goal=step.get("description", ""),
                        action={"skill": skill_name, "params": params},
                        result=result,
                        feedback=f"Executed in {duration:.2f}s",
                    )
                return result

            if attempt < max_attempts - 1 and enable_self_correct:
                newagent_dir = Path(__file__).parent.parent.parent
                skill_file = newagent_dir / "src" / "skills" / "generated" / f"{skill_name}.py"

                if skill_file.exists():
                    logger.warning(f"Skill {skill_name} failed, attempting self-correction...")

                    with open(skill_file, "r", encoding="utf-8") as f:
                        original_code = f.read()

                    error_msg = result.get("error", "Unknown error")
                    try:
                        self.self_correct(skill_name, error_msg, original_code)
                        logger.info("Self-correction completed, retrying...")
                        skill = self.registry.get(skill_name)
                        continue
                    except Exception as e:
                        logger.error(f"Self-correction failed: {e}")
                        break
                else:
                    break

        return result

    def execute_plan(
        self,
        browser: BrowserManager,
        steps: List[Dict],
        task_id: str = None,
        prior_results: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict]:
        """执行完整计划

        Args:
            browser: BrowserManager实例
            steps: 步骤列表
            task_id: 任务ID
            prior_results: 执行前已存在的前序结果（用于参数引用解析）

        Returns:
            执行结果列表（仅包含本次执行步骤，不包含 prior_results）
        """
        resolved_history = list(prior_results or [])
        results: List[Dict[str, Any]] = []

        for i, step in enumerate(steps, 1):
            logger.log_step(i, step.get("description", step.get("skill")), "START")

            params = step.get("params", {})
            resolved_params = self._resolve_params(params, resolved_history)
            step["params"] = resolved_params

            result = self.execute_step(browser, step, task_id)
            results.append(result)
            resolved_history.append(result)

            if not result.get("success"):
                logger.error(f"Step {i} failed: {result.get('error')}")
                break

            logger.log_step(i, step.get("description", step.get("skill")), "DONE")

            if step.get("skill") == "vision_analyze" and result.get("success"):
                decision_type = result.get("result", {}).get("decision_type", "")
                if decision_type == "analysis":
                    logger.info("Task is analysis-only, no further execution needed")
                    browser.send_output_to_panel("✓ 分析完成（无需交互操作）", "#00ff00")
                    decision = result.get("result", {}).get("decision", "")
                    if decision:
                        browser.send_output_to_panel(f"分析结果: {decision}", "#ffffff")
                    break

        return results

    def _resolve_params(self, params: Dict, previous_results: List[Dict]) -> Dict:
        """解析参数中的引用"""
        import re

        resolved = {}

        for key, value in params.items():
            if isinstance(value, str) and "{{" in value and "}}" in value:
                pattern = r'\{\{step(\d+)\.result\.([^}]+)\}\}'
                match = re.search(pattern, value)

                if match:
                    step_num = int(match.group(1))
                    field_path = match.group(2)

                    if 0 < step_num <= len(previous_results):
                        prev_result = previous_results[step_num - 1]

                        if prev_result.get("success"):
                            result_data = prev_result.get("result", {})
                            field_value = result_data.get(field_path)

                            if field_value is not None:
                                resolved[key] = field_value
                                logger.info(
                                    f"Resolved param {key}: {{{{step{step_num}.result.{field_path}}}}} -> {field_value}"
                                )
                            else:
                                logger.warning(f"Field {field_path} not found in step {step_num} result")
                                resolved[key] = value
                        else:
                            logger.warning(f"Step {step_num} failed, cannot resolve reference")
                            resolved[key] = value
                    else:
                        logger.warning(f"Invalid step reference: step{step_num}")
                        resolved[key] = value
                else:
                    resolved[key] = value
            else:
                resolved[key] = value

        return resolved

    def generate_skill(self, skill_name: str, requirement: str) -> bool:
        """生成新技能"""
        logger.info(f"Generating new skill: {skill_name}")

        existing_skills = self.registry.list_all()
        skills_desc = []
        for name in existing_skills[:5]:
            skill = self.registry.get(name)
            if skill:
                skills_desc.append(f"- {name}: {skill.description}")

        existing_skills_text = "\n".join(skills_desc)
        prompt = self.prompts["skill_generation_prompt"].format(
            requirement=requirement,
            existing_skills=existing_skills_text,
            skill_name=skill_name,
        )

        try:
            generated_code = self.vlm.chat(
                messages=[{"role": "user", "content": prompt}]
            )

            import re
            if isinstance(generated_code, str) and "```python" in generated_code:
                generated_code = re.sub(r"```python\s*", "", generated_code)
                generated_code = re.sub(r"```\s*$", "", generated_code)

            if not isinstance(generated_code, str):
                logger.error(f"Skill generation did not return code: {generated_code}")
                return False

            newagent_dir = Path(__file__).parent.parent.parent
            file_path = newagent_dir / "src" / "skills" / "generated" / f"{skill_name}.py"
            file_path.parent.mkdir(parents=True, exist_ok=True)

            with open(file_path, "w", encoding="utf-8") as f:
                f.write(generated_code)

            logger.info(f"Skill {skill_name} generated and saved to {file_path}")

            self.registry.reload_generated_skills()
            self.tool_retrieval.refresh_index()

            logger.info(f"Skill {skill_name} loaded successfully")
            return True

        except Exception as e:
            logger.error(f"Failed to generate skill {skill_name}: {e}", exc_info=True)
            return False

    def self_correct(self, skill_name: str, error: str, code: str) -> str:
        """自我修正技能代码"""
        logger.info(f"Self-correction for skill: {skill_name}")

        prompt = self.prompts["self_correction_prompt"].format(
            skill_name=skill_name, error=error, original_code=code, params={}
        )

        corrected_code = self.vlm.chat(messages=[{"role": "user", "content": prompt}])

        file_path = Path(f"src/skills/generated/{skill_name}.py")
        file_path.parent.mkdir(parents=True, exist_ok=True)

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(corrected_code)

        self.registry.reload_generated_skills()

        logger.info(f"Skill {skill_name} corrected and reloaded")
        return corrected_code

    def reflect(self, goal: str, steps: List[Dict], results: List[Dict], browser=None) -> Dict:
        """反思阶段"""
        logger.info("Reflection phase started")

        import json

        verification_lines = []
        executed_skills = [step.get("skill") for step in steps]
        if browser:
            try:
                if "vision_brush" in executed_skills:
                    brush_info = get_brush_feedback(browser.page)
                    if brush_info.get("hasBrush"):
                        pos = brush_info["position"]
                        verification_lines.extend(
                            [
                                "- 检测到刷选框存在",
                                (
                                    f"- 刷选框位置: left={pos['left']:.1f}, top={pos['top']:.1f}, "
                                    f"width={pos['width']:.1f}, height={pos['height']:.1f}"
                                ),
                                "- 请结合截图判断选区是否覆盖了目标区域",
                            ]
                        )
                    else:
                        verification_lines.append("- ⚠️ 未检测到刷选框，刷选任务可能未生效")

                if any(skill in executed_skills for skill in ["click", "hover"]):
                    verification_lines.append("- 请重点检查目标控件、tooltip、高亮或页面状态是否发生预期变化")

                if not verification_lines:
                    verification_lines.append("- 请根据截图中的可见变化验证任务是否达成")
            except Exception as e:
                logger.warning(f"Failed to collect reflection verification info: {e}")
                verification_lines = [f"- 验证失败: {str(e)}"]

        verification_info = ""
        if verification_lines:
            verification_info = "\n\n**客观验证信息**：\n" + "\n".join(verification_lines)

        prompt = self.prompts["reflection_prompt"].format(
            goal=goal,
            steps=json.dumps(steps, ensure_ascii=False),
            results=json.dumps(results, ensure_ascii=False),
        ) + verification_info

        images = []
        if browser:
            try:
                screenshot_path = browser.screenshot()
                images.append(screenshot_path)
                logger.info(f"Reflection with screenshot: {screenshot_path}")
            except Exception as e:
                logger.warning(f"Failed to take screenshot for reflection: {e}")

        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}],
            images=images if images else None,
            response_format="json",
        )

        logger.info(f"Reflection result: {response}")
        return response


planner = AgentPlanner()
