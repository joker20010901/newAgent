"""
Phase 1 最小 reward 骨架。
"""
from typing import Dict, Any


class RewardModel:
    """最小奖励模型。"""

    def compute(self, verification: Dict[str, Any]) -> float:
        status = verification.get("status", "fail")
        score = float(verification.get("score", 0.0) or 0.0)
        details = verification.get("details", {}) or {}
        task_signal = details.get("task_signal")
        overlap_iou = details.get("overlap_iou", details.get("iou"))
        action_validity = details.get("action_validity")
        capability_awareness = details.get("capability_awareness")
        execution_success = details.get("execution_success")
        success_strength = details.get("success_strength")
        success_type = details.get("success_type")
        state_changed = details.get("state_changed")
        wrong_target = details.get("tooltip_text_match") is False or details.get("control_state_match") is False

        reward = -0.01
        if status == "partial":
            reward += 0.2
        elif status == "success":
            reward += 0.45 if success_strength == "weak" else 1.0

        reward += max(0.0, min(score, 1.0)) * 0.1

        if task_signal is True:
            reward += 0.1
        elif task_signal is False:
            reward -= 0.1

        if overlap_iou is not None:
            reward += max(0.0, min(float(overlap_iou), 1.0)) * 0.2

        if action_validity is False:
            reward -= 0.2
        elif action_validity is True:
            reward += 0.05

        if capability_awareness is True:
            reward += 0.05

        if execution_success is False and status == "fail":
            reward -= 0.05

        if wrong_target:
            reward -= 0.25

        if (
            execution_success is True
            and state_changed is False
            and success_type in {"ui_state_change", "region_iou", "view_state"}
        ):
            reward -= 0.15

        return reward
