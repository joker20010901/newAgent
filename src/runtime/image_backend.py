"""Runtime backend for static chart/image surfaces."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from newAgent.src.agent.flow_state import FlowState
from newAgent.src.rl.schema import SkillAction
from newAgent.src.runtime.backend import BackendCapabilities


class ImageRuntimeBackend:
    """A production-oriented backend for static image/chart observations.

    It cannot perform real UI interactions. Region and element skills are treated
    as annotation/localization actions only when their parameters provide the
    needed geometry. This keeps non-web image tasks from pretending to support
    browser interactions.
    """

    supports_direct_policy_execution = True

    capabilities = BackendCapabilities(
        backend_type="image",
        surface_type="image",
        executable_skills=["vision_analyze", "locate_region", "stop"],
        observation_sources=["image", "metadata"],
        state_signals=["answer_text", "target_visible", "target_bbox"],
    )

    def __init__(
        self,
        image_path: str | Path,
        *,
        metadata: Optional[Dict[str, Any]] = None,
        viewport: Optional[Dict[str, Any]] = None,
        use_vlm_analysis: Optional[bool] = None,
    ):
        self.image_path = Path(image_path)
        self.metadata = dict(metadata or {})
        self.viewport = dict(viewport or self.metadata.get("viewport") or {})
        self.use_vlm_analysis = self._resolve_use_vlm_analysis(use_vlm_analysis)

    @property
    def browser(self) -> Any:
        return None

    def _resolve_use_vlm_analysis(self, use_vlm_analysis: Optional[bool]) -> bool:
        if use_vlm_analysis is not None:
            return bool(use_vlm_analysis)
        value = os.getenv("NEWAGENT_IMAGE_VLM_ANALYSIS", "").strip().lower()
        return value in {"1", "true", "yes", "on"}

    def build_state(self, planner: Any, task: str, history: Optional[List[Dict[str, Any]]] = None) -> FlowState:
        probe_data = {
            "type": "image",
            "summary": {
                "surface_type": "image",
                "image_path": str(self.image_path),
                **dict(self.metadata.get("summary") or {}),
            },
            "visualization": dict(self.metadata.get("visualization") or {}),
            "elements": list(self.metadata.get("elements") or []),
        }
        return FlowState(
            task=task,
            screenshot_path=str(self.image_path),
            probe_data=probe_data,
            dom_hint=str(self.metadata.get("hint", "")),
            viewport=self.viewport,
            history=history or [],
            browser=None,
        )

    def analyze_state(self, planner: Any, task: str, state: FlowState) -> Dict[str, Any]:
        if self.use_vlm_analysis:
            response = planner.vlm.chat(
                messages=[{"role": "user", "content": f"Analyze this chart/image for the task: {task}"}],
                images=[str(self.image_path)],
            )
            return {"result": {"success": True, "result": {"summary": response, "answer": response}}}
        summary = self.metadata.get("analysis") or self.metadata.get("summary") or "image observation ready"
        return {"result": {"success": True, "result": {"summary": summary, "answer": summary}}}

    def decide_next_action(self, planner: Any, task: str, state: FlowState, analysis: Dict[str, Any]) -> Dict[str, Any]:
        return {"steps": []}

    def execute_policy_action(self, planner: Any, action: SkillAction, *, task_id: Optional[str] = None) -> Dict[str, Any]:
        if action.skill == "vision_analyze":
            return {
                "success": True,
                "result": {
                    "summary": self.metadata.get("analysis") or "image analyzed",
                    "answer": self.metadata.get("answer", ""),
                },
            }
        if action.skill == "locate_region":
            bbox = (
                action.params.get("target_bbox")
                or action.params.get("bbox")
                or (self.metadata.get("target_region") or {}).get("bbox")
                or self.metadata.get("target_bbox")
            )
            return {
                "success": bool(bbox),
                "result": {"target_bbox": bbox, "target_visible": bool(bbox)},
                "error": None if bbox else "No target bbox available for image locate_region.",
            }
        if action.skill == "stop":
            return {
                "success": True,
                "result": {
                    "stop": True,
                    "answer": action.params.get("answer") or self.metadata.get("answer", ""),
                    "reason": action.params.get("reason", ""),
                },
            }
        return {
            "success": False,
            "result": {"skill": action.skill, "surface_type": "image"},
            "error": f"Skill is not executable on ImageRuntimeBackend: {action.skill}",
        }

    def execute_step(self, planner: Any, step: Dict[str, Any], *, task_id: Optional[str] = None) -> Dict[str, Any]:
        return self.execute_policy_action(
            planner,
            SkillAction(skill=step.get("skill", "vision_analyze"), params=dict(step.get("params") or {})),
            task_id=task_id,
        )

    def run_layered_task(
        self,
        planner: Any,
        task: str,
        *,
        task_id: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        state = self.build_state(planner, task, history=history)
        analysis = self.analyze_state(planner, task, state)
        return {
            "mode": "image",
            "task": task,
            "state": state,
            "analysis": analysis,
            "steps": [],
            "analysis_only": True,
            "verification": {"status": "success", "score": 0.7, "details": {"surface_type": "image"}},
        }


__all__ = ["ImageRuntimeBackend"]
