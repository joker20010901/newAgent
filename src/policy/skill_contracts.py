"""Skill parameter contracts for policy actions."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List


SKILL_PARAMETER_CONTRACTS: Dict[str, Dict[str, Any]] = {
    "vision_analyze": {
        "required": [],
        "params": {"focus": "brief analysis target", "expected_output": "summary | target | answer"},
    },
    "locate_region": {
        "required": ["target"],
        "params": {"target": "visual target description", "reference_chart_id": "optional chart id"},
    },
    "click": {
        "required": [],
        "one_of": ["target_bbox", "click_point"],
        "params": {
            "target_bbox": [0, 0, 0, 0],
            "click_point": [0, 0],
            "coordinate_space": "screen_px | norm_0_1000 (default: screen_px)",
            "expected_state_change": "optional",
        },
    },
    "hover": {
        "required": [],
        "one_of": ["target_bbox", "hover_point"],
        "params": {
            "target_bbox": [0, 0, 0, 0],
            "hover_point": [0, 0],
            "coordinate_space": "screen_px | norm_0_1000 (default: screen_px)",
            "expected_tooltip": "optional",
        },
    },
    "drag_control": {
        "required": [],
        "one_of": ["start_point", "target_bbox"],
        "params": {
            "target_bbox": [0, 0, 0, 0],
            "start_point": [0, 0],
            "end_point": [0, 0],
            "coordinate_space": "screen_px | norm_0_1000 (default: screen_px)",
            "target_value": "optional slider/dropdown target value",
            "expected_state_change": "optional",
        },
    },
    "vision_brush": {
        "required": [],
        "one_of": ["target_region", "bbox"],
        "params": {
            "target_region": {
                "description": "target region",
                "bbox": [0, 0, 0, 0],
                "coordinate_space": "screen_px | norm_0_1000 (default: screen_px)",
            },
            "bbox": [0, 0, 0, 0],
            "coordinate_space": "screen_px | norm_0_1000 (default: screen_px)",
            "interaction": {"mode": "drag_rectangle", "start": [0, 0], "end": [0, 0], "tolerance_px": 12},
            "verification_hint": {"expected_iou_min": 0.5},
        },
    },
    "scroll": {
        "required": ["direction"],
        "params": {"direction": "up | down | left | right", "distance_px": 0, "stop_condition": "optional"},
    },
    "zoom": {
        "required": ["scale"],
        "params": {"scale": 1.0, "center": [0, 0], "reason": "optional"},
    },
    "pan": {
        "required": ["direction"],
        "params": {"direction": "up | down | left | right", "distance_px": 0, "reason": "optional"},
    },
    "stop": {
        "required": [],
        "params": {"answer": "optional final answer", "reason": "why task is complete"},
    },
    "decompose_task": {
        "required": ["subtasks"],
        "params": {"subtasks": ["ordered subtask descriptions"], "reason": "why decomposition is needed"},
    },
    "request_capability": {
        "required": ["missing_capability"],
        "params": {"missing_capability": "capability name", "reason": "why current skills are insufficient"},
    },
    "ask_human": {
        "required": ["question"],
        "params": {
            "question": "concise user-facing question",
            "options": ["optional candidate plans or target choices"],
            "reason": "why human feedback is needed",
        },
    },
    "stage1_replan": {
        "required": ["failure_summary"],
        "params": {
            "failure_summary": "why the high-level plan or chart understanding is invalid",
            "reason": "why Stage 1 should be revisited",
        },
    },
    "unsupported": {
        "required": ["reason"],
        "params": {"reason": "why task cannot be completed safely"},
    },
    "propose_new_skill": {
        "required": ["skill_name", "capability"],
        "params": {"skill_name": "new skill name", "capability": "what it should do", "reason": "why needed"},
    },
    "invalid_action": {
        "required": ["error"],
        "params": {"error": "parser/runtime error", "raw_output": "raw model output"},
    },
}


def parameter_contracts_for(skills: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    return {skill: SKILL_PARAMETER_CONTRACTS[skill] for skill in skills if skill in SKILL_PARAMETER_CONTRACTS}


def validate_skill_params(skill: str, params: Dict[str, Any] | None) -> Dict[str, Any]:
    params = dict(params or {})
    contract = SKILL_PARAMETER_CONTRACTS.get(skill)
    if not contract:
        return {
            "valid": False,
            "errors": [f"No parameter contract for skill: {skill}"],
            "warnings": [],
        }

    errors: List[str] = []
    warnings: List[str] = []
    for field in contract.get("required", []):
        if field not in params or params.get(field) in (None, "", []):
            errors.append(f"Missing required param: {field}")

    one_of = contract.get("one_of") or []
    if one_of and not any(params.get(field) not in (None, "", []) for field in one_of):
        errors.append(f"At least one of these params is required: {', '.join(one_of)}")

    for bbox_field in ["bbox", "target_bbox"]:
        if bbox_field in params and not _is_number_list(params[bbox_field], 4):
            errors.append(f"{bbox_field} must be a numeric [x1, y1, x2, y2] list")
    for point_field in ["click_point", "hover_point", "center", "start_point", "end_point"]:
        if point_field in params and not _is_number_list(params[point_field], 2):
            errors.append(f"{point_field} must be a numeric [x, y] list")

    target_region = params.get("target_region")
    if isinstance(target_region, dict) and "bbox" in target_region and not _is_number_list(target_region["bbox"], 4):
        errors.append("target_region.bbox must be a numeric [x1, y1, x2, y2] list")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "contract": contract,
    }


def _is_number_list(value: Any, length: int) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) != length:
        return False
    return all(isinstance(item, (int, float)) for item in value)


__all__ = ["SKILL_PARAMETER_CONTRACTS", "parameter_contracts_for", "validate_skill_params"]
