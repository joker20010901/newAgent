"""Shared framework contract for trace, SFT, and RL exports."""

from __future__ import annotations

from typing import Any, Dict, List


STAGE1_OUTPUTS = [
    "task_intent",
    "static_chart_context",
    "high_level_interaction_plan",
    "candidate_plans",
    "interaction_brief",
    "selected_plan",
    "success_criteria",
]

TOOL_SPACE = [
    "vision_analyze",
    "locate_region",
    "hover",
    "click",
    "vision_brush",
    "drag_control",
    "scroll",
    "zoom",
    "pan",
    "stop",
    "ask_human",
    "stage1_replan",
]

RL_TRAINABLE_MODULES = ["InteractionPolicyAgent"]
SFT_TRAINABLE_MODULES = ["TaskIntentParser", "HighLevelPlanner", "InteractionPolicyAgent", "RecoveryDecision"]
NON_TRAINABLE_MODULES = [
    "ObservationBuilder",
    "ChartStateParser",
    "GroundingResolverGeometry",
    "Executor",
    "Verifier",
    "RewardModel",
    "OpenTraceLogger",
]

RL_ACTION_SPACE = [
    "tool_choice",
    "candidate_choice",
    "retry_strategy",
    "stop_or_continue",
    "stage1_replan",
    "ask_human",
]


def framework_contract() -> Dict[str, Any]:
    return {
        "name": "OpenTrace Interactive Chart Agent",
        "default_loop": "stage_2_only",
        "global_replanning_condition": "stage_1_revisited_only_for_global_plan_errors",
        "stage1_outputs": list(STAGE1_OUTPUTS),
        "stage2_loop": [
            "InteractionPolicyAgent",
            "GroundingResolver",
            "Executor",
            "PostActionObserver",
            "VerifierCritic",
            "RecoveryFeedback",
        ],
    }


def design_space() -> Dict[str, Any]:
    return {
        "task_goal_space": [
            "retrieve_value",
            "compare_values",
            "find_trends",
            "correlate",
            "discover_distribution",
            "locate_outliers",
            "explore_topology",
            "part_to_whole",
            "filter_or_select",
            "summarize",
        ],
        "tool_space": list(TOOL_SPACE),
        "grounding_object_space": [
            "mark",
            "legend",
            "axis",
            "panel",
            "brushable_region",
            "control",
            "tooltip",
            "viewport",
        ],
        "verification_space": [
            "tooltip_visible",
            "click_hit",
            "ui_state_change",
            "region_iou",
            "view_state",
            "target_visible",
            "answer_quality",
        ],
        "recovery_space": [
            "reground_target",
            "change_tool",
            "improve_observation",
            "retry_execution",
            "ask_human",
            "stage1_replan",
            "abort",
        ],
    }


def training_boundary() -> Dict[str, List[str]]:
    return {
        "sft_trainable_modules": list(SFT_TRAINABLE_MODULES),
        "rl_trainable_modules": list(RL_TRAINABLE_MODULES),
        "non_trainable_modules": list(NON_TRAINABLE_MODULES),
    }


def rl_training_target() -> Dict[str, Any]:
    return {
        "module": "InteractionPolicyAgent",
        "objective": "next_action_policy",
        "learns": list(RL_ACTION_SPACE),
        "does_not_learn": [
            "raw_dom_observation",
            "svg_geometry_parsing",
            "pixel_coordinate_arithmetic",
            "browser_execution",
            "verifier_reward",
        ],
    }


def rl_action_space() -> List[str]:
    return list(RL_ACTION_SPACE)


__all__ = [
    "RL_ACTION_SPACE",
    "STAGE1_OUTPUTS",
    "TOOL_SPACE",
    "design_space",
    "framework_contract",
    "rl_action_space",
    "rl_training_target",
    "training_boundary",
]
