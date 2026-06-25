"""Parse user tasks into chart interaction intent."""

from __future__ import annotations

import re
import os
from typing import Any, Callable, Dict, Iterable, List, Optional

from newAgent.src.interaction.models import TaskIntent
from newAgent.src.rl.schema import ANALYTIC_TASK_TYPES, TaskSpec, default_allowed_skills
from newAgent.src.tasks import classify_task_spec
from newAgent.src.utils.vlm_client import VLMClient


COLOR_TERMS = {
    "red": {"red", "crimson", "scarlet", "#f00", "#ff0000", "红", "红色"},
    "blue": {"blue", "#00f", "#0000ff", "蓝", "蓝色"},
    "green": {"green", "#0f0", "#00ff00", "绿", "绿色"},
    "yellow": {"yellow", "#ff0", "#ffff00", "黄", "黄色"},
    "orange": {"orange", "橙", "橙色"},
    "purple": {"purple", "violet", "紫", "紫色"},
    "black": {"black", "#000", "#000000", "黑", "黑色"},
    "white": {"white", "#fff", "#ffffff", "白", "白色"},
    "gray": {"gray", "grey", "灰", "灰色"},
}

TARGET_TERMS = {
    "bar": {"bar", "bars", "column", "columns", "柱", "柱子", "柱状"},
    "dense": {"dense", "densest", "cluster", "crowded", "密集", "簇"},
    "highest": {"highest", "largest", "maximum", "max", "top", "tallest", "最高", "最大"},
    "line": {"line", "lines", "curve", "series", "线", "折线", "曲线", "系列"},
    "lowest": {"lowest", "smallest", "minimum", "min", "bottom", "最低", "最小"},
    "peak": {"peak", "peaks", "localmax", "localmaximum", "峰值", "峰"},
    "legend": {"legend", "图例"},
    "tooltip": {"tooltip", "hover", "提示框", "悬停"},
    "filter": {"filter", "select", "button", "menu", "筛选", "过滤", "选择", "菜单"},
    "button": {"button", "buttons", "control", "controls", "toggle", "dropdown", "slider", "按钮", "控件", "开关", "下拉", "滑块"},
}


LLMIntentCallable = Callable[[str, TaskSpec, Dict[str, Any]], Dict[str, Any]]


class TaskIntentParser:
    """Convert raw task text or TaskSpec into a stable policy intent."""

    TASK_LEVELS = {"analysis_only", "element_centric", "region_centric", "view_navigation", "composed", "unknown"}
    ANALYTIC_TASK_TYPES = ANALYTIC_TASK_TYPES
    SUCCESS_TYPES = {
        "general",
        "answer_quality",
        "tooltip_visible",
        "click_hit",
        "ui_state_change",
        "region_iou",
        "view_state",
        "target_visible",
    }
    INTERACTION_FORMS = {"analysis", "element", "region", "view"}

    def __init__(
        self,
        *,
        use_llm: Optional[bool] = None,
        llm_client: Optional[Any] = None,
        llm_fn: Optional[LLMIntentCallable] = None,
    ) -> None:
        self.use_llm = self._resolve_use_llm(use_llm)
        self.llm_client = llm_client
        self.llm_fn = llm_fn

    def parse(self, task: Any) -> TaskIntent:
        task_spec = classify_task_spec(task)
        instruction = task_spec.instruction or task_spec.task_id
        rule_target_hints = self._target_hints(instruction)
        llm_payload = self._llm_intent(instruction, task_spec, rule_target_hints) if self.use_llm else {}
        llm_used = bool(llm_payload) and not bool(llm_payload.get("error"))
        task_spec = self._merge_llm_task_spec(task_spec, llm_payload)
        target_hints = self._merge_target_hints(rule_target_hints, dict(llm_payload.get("target_hints") or {}))
        interaction_sequence = self._interaction_sequence(instruction)
        design_space = self._task_design_space(
            task_spec=task_spec,
            target_hints=target_hints,
            interaction_sequence=interaction_sequence,
        )
        return TaskIntent(
            task_id=task_spec.task_id,
            instruction=instruction,
            task_level=task_spec.task_level,
            analytic_task_type=task_spec.analytic_task_type,
            secondary_task_types=list(task_spec.secondary_task_types),
            interaction_forms=list(task_spec.interaction_forms),
            success_type=task_spec.success_type,
            allowed_skills=list(task_spec.allowed_skills),
            intent_family=self._intent_family(task_spec),
            target_hints=target_hints,
            output_requirements=self._output_requirements(task_spec),
            metadata={
                "source": "LLMTaskIntentParser+TaskClassifier" if llm_used else "TaskClassifier",
                "task_spec": task_spec.to_dict(),
                "target_semantics": target_hints,
                "success_criteria": self._success_criteria(task_spec),
                "design_space": design_space,
                "interaction_strategy_deferred": bool(
                    ((task_spec.metadata or {}).get("task_classifier") or {}).get("interaction_strategy_deferred")
                ),
                "interaction_sequence": interaction_sequence,
                "llm_intent": llm_payload,
                "llm_enabled": bool(self.use_llm),
            },
        )

    def task_spec_from_intent(self, intent: TaskIntent) -> TaskSpec:
        original = dict((intent.metadata or {}).get("task_spec") or {})
        original_metadata = dict(original.get("metadata") or {})
        return TaskSpec(
            task_id=intent.task_id,
            instruction=intent.instruction,
            page=dict(original.get("page") or {}),
            success_type=intent.success_type,
            task_level=intent.task_level,
            analytic_task_type=intent.analytic_task_type,
            secondary_task_types=list(intent.secondary_task_types),
            interaction_forms=list(intent.interaction_forms),
            allowed_skills=list(intent.allowed_skills),
            ground_truth=dict(original.get("ground_truth") or {}),
            metadata={**original_metadata, **dict(intent.metadata)},
        )

    def _intent_family(self, task_spec: TaskSpec) -> str:
        classifier_meta = dict((task_spec.metadata or {}).get("task_classifier") or {})
        if classifier_meta.get("interaction_strategy_deferred"):
            if task_spec.analytic_task_type != "unknown":
                return task_spec.analytic_task_type
            if task_spec.success_type == "answer_quality":
                return "analysis_answer"
            return "chart_task"
        forms = set(task_spec.interaction_forms)
        if "view" in forms:
            return "view_navigation"
        if "region" in forms:
            return "region_selection"
        if "element" in forms:
            return "element_interaction"
        if task_spec.success_type == "answer_quality":
            return "analysis_answer"
        return "general_interaction"

    def _target_hints(self, instruction: str) -> Dict[str, Any]:
        text = self._tokens(instruction)
        colors = [color for color, terms in COLOR_TERMS.items() if self._intersects(text, terms)]
        target_terms = [name for name, terms in TARGET_TERMS.items() if self._intersects(text, terms)]
        time_interval = self._time_interval(instruction)
        return {
            "colors": colors,
            "target_terms": target_terms,
            "time_interval": time_interval,
            "raw_terms": sorted(text),
        }

    def _resolve_use_llm(self, use_llm: Optional[bool]) -> bool:
        if use_llm is not None:
            return bool(use_llm)
        value = os.getenv("NEWAGENT_TASK_INTENT_LLM", "").strip().lower()
        return value in {"1", "true", "yes", "on"}

    def _llm_intent(self, instruction: str, task_spec: TaskSpec, rule_target_hints: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if self.llm_fn is not None:
                payload = self.llm_fn(instruction, task_spec, rule_target_hints)
            else:
                client = self.llm_client or VLMClient()
                payload = client.chat(
                    [
                        {
                            "role": "system",
                            "content": self._llm_system_prompt(),
                        },
                        {
                            "role": "user",
                            "content": self._llm_user_prompt(instruction, task_spec, rule_target_hints),
                        },
                    ],
                    response_format="json",
                )
        except Exception as exc:
            return {"error": str(exc), "source": "llm_exception"}
        return self._sanitize_llm_payload(payload)

    def _llm_system_prompt(self) -> str:
        return (
            "You parse user instructions for an interactive chart agent. "
            "Return only a JSON object. Do not include markdown. "
            "Classify analytic_task_type by visualization analysis intent, not mouse actions. "
            "Use analytic_task_type in [retrieve_value, compare_values, find_extremum, determine_range, "
            "discover_distribution, find_trends, correlate, locate_outliers, cluster, part_to_whole, "
            "summarize, explore_topology, filter_or_select, compute_derived_value, unknown]. "
            "Use these enums: task_level in [analysis_only, element_centric, region_centric, view_navigation, composed, unknown]; "
            "interaction_forms items in [analysis, element, region, view]; "
            "success_type in [answer_quality, tooltip_visible, click_hit, ui_state_change, region_iou, view_state, target_visible, general]. "
            "Extract target_hints such as colors, target_terms, time_interval, series, legend, controls. "
            "For Chinese time like 十点到两点, normalize the end to 14:00 when appropriate."
        )

    def _llm_user_prompt(
        self,
        instruction: str,
        task_spec: TaskSpec,
        rule_target_hints: Dict[str, Any],
    ) -> str:
        return (
            "Parse this chart interaction task into JSON with keys: "
            "analytic_task_type, secondary_task_types, task_level, interaction_forms, success_type, "
            "target_hints, intent_family, confidence, rationale.\n"
            f"instruction: {instruction}\n"
            f"rule_task_spec: {task_spec.to_dict()}\n"
            f"rule_target_hints: {rule_target_hints}\n"
            "Return a compact JSON object."
        )

    def _sanitize_llm_payload(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        if payload.get("error"):
            return {"error": payload.get("error"), "raw": payload.get("raw")}
        result: Dict[str, Any] = {"source": "llm"}
        analytic_task_type = str(payload.get("analytic_task_type") or "").strip()
        if analytic_task_type in self.ANALYTIC_TASK_TYPES:
            result["analytic_task_type"] = analytic_task_type
        secondary_task_types = [
            str(item).strip()
            for item in payload.get("secondary_task_types") or []
        ]
        secondary_task_types = [
            item for item in secondary_task_types
            if item in self.ANALYTIC_TASK_TYPES and item != analytic_task_type
        ]
        if secondary_task_types:
            result["secondary_task_types"] = self._dedupe(secondary_task_types)
        task_level = str(payload.get("task_level") or "").strip()
        if task_level in self.TASK_LEVELS:
            result["task_level"] = task_level
        success_type = str(payload.get("success_type") or "").strip()
        if success_type in self.SUCCESS_TYPES:
            result["success_type"] = success_type
        forms = [str(item).strip() for item in payload.get("interaction_forms") or []]
        forms = [item for item in forms if item in self.INTERACTION_FORMS]
        if forms:
            result["interaction_forms"] = self._dedupe(forms)
        intent_family = str(payload.get("intent_family") or "").strip()
        if intent_family:
            result["intent_family"] = intent_family
        hints = dict(payload.get("target_hints") or {})
        result["target_hints"] = self._sanitize_llm_target_hints(hints)
        if payload.get("confidence") is not None:
            try:
                result["confidence"] = max(0.0, min(1.0, float(payload.get("confidence"))))
            except (TypeError, ValueError):
                pass
        if payload.get("rationale"):
            result["rationale"] = str(payload.get("rationale"))[:500]
        return result

    def _sanitize_llm_target_hints(self, hints: Dict[str, Any]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for key in ("colors", "target_terms", "series", "legend", "controls"):
            values = hints.get(key)
            if isinstance(values, list):
                result[key] = self._dedupe(str(item).strip() for item in values if str(item).strip())
            elif isinstance(values, str) and values.strip():
                result[key] = [values.strip()]
        interval = hints.get("time_interval")
        if isinstance(interval, dict):
            normalized = self._normalize_llm_time_interval(interval)
            if normalized:
                result["time_interval"] = normalized
        return result

    def _normalize_llm_time_interval(self, interval: Dict[str, Any]) -> Dict[str, Any]:
        start_label = str(interval.get("start_label") or interval.get("start") or "").strip()
        end_label = str(interval.get("end_label") or interval.get("end") or "").strip()
        start_hour = self._coerce_hour(interval.get("start_hour"), start_label)
        end_hour = self._coerce_hour(interval.get("end_hour"), end_label)
        start_minute = self._coerce_minute(interval.get("start_minute"), start_label)
        end_minute = self._coerce_minute(interval.get("end_minute"), end_label)
        if start_hour is None or end_hour is None:
            return {}
        return self._normalize_time_interval(
            start_hour,
            start_minute or 0,
            end_hour,
            end_minute or 0,
            str(interval.get("raw_text") or f"{start_label}-{end_label}"),
        )

    def _coerce_hour(self, value: Any, label: str) -> Optional[int]:
        try:
            if value is not None:
                return int(value)
        except (TypeError, ValueError):
            pass
        match = re.search(r"(?<!\d)([01]?\d|2[0-3])(?::[0-5]\d)?", str(label or ""))
        return int(match.group(1)) if match else None

    def _coerce_minute(self, value: Any, label: str) -> Optional[int]:
        try:
            if value is not None:
                return int(value)
        except (TypeError, ValueError):
            pass
        match = re.search(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)", str(label or ""))
        return int(match.group(2)) if match else 0

    def _merge_llm_task_spec(self, task_spec: TaskSpec, payload: Dict[str, Any]) -> TaskSpec:
        if not payload or payload.get("error"):
            return task_spec
        analytic_task_type = str(payload.get("analytic_task_type") or task_spec.analytic_task_type)
        secondary_task_types = list(payload.get("secondary_task_types") or task_spec.secondary_task_types)
        success_type = str(payload.get("success_type") or task_spec.success_type)
        allowed_skills = list(task_spec.allowed_skills or default_allowed_skills("unknown"))
        metadata = dict(task_spec.metadata)
        metadata["llm_task_intent_parser"] = {
            "enabled": True,
            "used": True,
            "confidence": payload.get("confidence"),
            "rationale": payload.get("rationale", ""),
            "legacy_llm_task_level": str(payload.get("task_level") or ""),
            "legacy_llm_interaction_forms": list(payload.get("interaction_forms") or []),
            "interaction_strategy_deferred": True,
        }
        return TaskSpec(
            task_id=task_spec.task_id,
            instruction=task_spec.instruction,
            page=dict(task_spec.page or {}),
            success_type=success_type,
            task_level="unknown",
            analytic_task_type=analytic_task_type,
            secondary_task_types=secondary_task_types,
            interaction_forms=["analysis"],
            allowed_skills=allowed_skills,
            ground_truth=dict(task_spec.ground_truth or {}),
            metadata=metadata,
        )

    def _has_explicit_allowed_skills(self, task_spec: TaskSpec) -> bool:
        return bool(task_spec.allowed_skills) and list(task_spec.allowed_skills) != default_allowed_skills(task_spec.task_level)

    def _merge_target_hints(self, rule_hints: Dict[str, Any], llm_hints: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(rule_hints or {})
        for key in ("colors", "target_terms", "series", "legend", "controls"):
            values = list(merged.get(key) or []) + list(llm_hints.get(key) or [])
            if values:
                merged[key] = self._dedupe(values)
        if llm_hints.get("time_interval"):
            merged["time_interval"] = dict(llm_hints.get("time_interval") or {})
        return merged

    def _dedupe(self, values: Iterable[Any]) -> List[str]:
        seen: set[str] = set()
        result: list[str] = []
        for value in values:
            text = str(value)
            if text not in seen:
                result.append(text)
                seen.add(text)
        return result

    def _output_requirements(self, task_spec: TaskSpec) -> Dict[str, Any]:
        return {
            "success_type": task_spec.success_type,
            "needs_final_answer": task_spec.success_type == "answer_quality",
            "needs_state_change": task_spec.success_type in {"ui_state_change", "view_state"},
            "needs_spatial_overlap": task_spec.success_type == "region_iou",
        }

    def _task_design_space(
        self,
        *,
        task_spec: TaskSpec,
        target_hints: Dict[str, Any],
        interaction_sequence: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        intents = self._interaction_intents(task_spec, target_hints, interaction_sequence)
        required_evidence = self._required_evidence(task_spec, intents)
        return {
            "task_goal": task_spec.analytic_task_type,
            "secondary_task_goals": list(task_spec.secondary_task_types),
            "success_type": task_spec.success_type,
            "interaction_intents": intents,
            "is_multi_step": self._is_multi_step(task_spec, interaction_sequence, intents),
            "required_evidence": required_evidence,
            "target_semantics": dict(target_hints or {}),
            "decision_agent_owns_tool_choice": True,
        }

    def _interaction_intents(
        self,
        task_spec: TaskSpec,
        target_hints: Dict[str, Any],
        interaction_sequence: List[Dict[str, Any]],
    ) -> List[str]:
        sequence_actions = {str(item.get("action") or "") for item in interaction_sequence}
        terms = set(target_hints.get("target_terms") or [])
        text = str(task_spec.instruction or "").lower()
        intents: list[str] = []
        if sequence_actions & {"hover"} or "tooltip" in terms or "tooltip" in text:
            intents.append("inspect")
        if sequence_actions & {"brush"} or task_spec.success_type == "region_iou":
            intents.append("select")
        if sequence_actions & {"filter", "click"} and (terms & {"legend", "filter", "button"} or "legend" in text or "filter" in text):
            intents.append("filter")
        if sequence_actions & {"zoom", "pan", "scroll"} or task_spec.success_type == "view_state":
            intents.append("navigate")
        if task_spec.success_type == "answer_quality" or "answer" in text or "which" in text or "what" in text:
            intents.append("answer")
        if task_spec.analytic_task_type in {"compare_values", "correlate"}:
            intents.append("compare")
        if not intents:
            intents.append("inspect" if task_spec.success_type == "tooltip_visible" else "answer")
        return self._dedupe(intents)

    def _required_evidence(self, task_spec: TaskSpec, intents: List[str]) -> List[str]:
        evidence: list[str] = []
        if task_spec.success_type == "tooltip_visible" or "inspect" in intents:
            evidence.append("tooltip_text")
        if task_spec.success_type == "region_iou" or "select" in intents:
            evidence.append("selected_count_or_brush_extent")
        if task_spec.success_type == "ui_state_change" or "filter" in intents:
            evidence.append("control_state")
        if task_spec.success_type == "view_state" or "navigate" in intents:
            evidence.append("axis_domain_or_view_state")
        if task_spec.success_type == "answer_quality" or "answer" in intents:
            evidence.append("answer_supported_by_chart_state")
        if not evidence:
            evidence.append("task_specific_state_evidence")
        return self._dedupe(evidence)

    def _is_multi_step(
        self,
        task_spec: TaskSpec,
        interaction_sequence: List[Dict[str, Any]],
        intents: List[str],
    ) -> bool:
        unique_actions = self._dedupe(str(item.get("action") or "") for item in interaction_sequence)
        if len(unique_actions) >= 2:
            return True
        if len(set(intents) - {"answer"}) >= 2:
            return True
        text = str(task_spec.instruction or "").lower()
        return any(term in text for term in (" then ", " after ", "first ", "next "))

    def _success_criteria(self, task_spec: TaskSpec) -> Dict[str, Any]:
        success_type = task_spec.success_type
        criteria = {
            "success_type": success_type,
            "ground_truth": dict(task_spec.ground_truth or {}),
            "verifier_should_check": [],
        }
        checks = criteria["verifier_should_check"]
        if success_type == "answer_quality":
            checks.extend(["answer_supported_by_chart_state", "final_response_quality"])
        elif success_type == "tooltip_visible":
            checks.extend(["tooltip_visible", "tooltip_text_matches_expected_when_available"])
        elif success_type == "region_iou":
            checks.extend(["post_action_selection_state", "brush_extent_or_selected_marks", "target_overlap_when_ground_truth_exists"])
        elif success_type == "view_state":
            checks.extend(["axis_domain_or_view_state_changed", "target_range_visible_when_available"])
        elif success_type == "ui_state_change":
            checks.extend(["control_state_changed", "intended_series_or_filter_state"])
        elif success_type == "target_visible":
            checks.extend(["target_visible_in_viewport"])
        elif success_type == "click_hit":
            checks.extend(["click_point_hits_target"])
        else:
            checks.extend(["task_specific_state_evidence"])
        return criteria

    def _interaction_sequence(self, instruction: str) -> List[Dict[str, Any]]:
        text = str(instruction or "").lower()
        patterns = [
            ("filter", r"\b(filter|toggle|hide)\b"),
            ("click", r"\b(click|select|choose|press)\b"),
            ("hover", r"\b(hover|tooltip|mouse\s*over)\b"),
            ("brush", r"\b(brush|lasso|select\s+region)\b"),
            ("zoom", r"\bzoom\b"),
            ("pan", r"\bpan\b"),
            ("scroll", r"\bscroll\b"),
        ]
        steps: list[dict[str, Any]] = []
        for action, pattern in patterns:
            for match in re.finditer(pattern, text):
                steps.append({"action": action, "offset": match.start(), "text": match.group(0)})
        steps.sort(key=lambda item: item["offset"])
        return steps

    def _tokens(self, instruction: str) -> set[str]:
        return set(re.findall(r"[a-zA-Z0-9#_\u4e00-\u9fff]+", str(instruction or "").lower()))

    def _intersects(self, tokens: Iterable[str], terms: Iterable[str]) -> bool:
        token_set = set(tokens)
        return any(term in token_set or any(term in token for token in token_set) for term in terms)

    def _time_interval(self, instruction: str) -> Dict[str, Any]:
        text = str(instruction or "").lower()
        numeric = re.search(
            r"(?P<start>\d{1,2})(?::(?P<start_minute>\d{2}))?\s*(?:点|时|hour|hours|am|pm)?\s*"
            r"(?:到|至|--|-|~|—|to)\s*"
            r"(?P<end>\d{1,2})(?::(?P<end_minute>\d{2}))?\s*(?:点|时|hour|hours|am|pm)?",
            text,
        )
        if numeric:
            start_hour = int(numeric.group("start"))
            end_hour = int(numeric.group("end"))
            start_minute = int(numeric.group("start_minute") or 0)
            end_minute = int(numeric.group("end_minute") or 0)
            return self._normalize_time_interval(start_hour, start_minute, end_hour, end_minute, numeric.group(0))

        chinese = re.search(
            r"(?P<start>[零〇一二两三四五六七八九十]{1,3})\s*(?:点|时)\s*"
            r"(?:到|至|--|-|~|—)\s*"
            r"(?P<end>[零〇一二两三四五六七八九十]{1,3})\s*(?:点|时)",
            text,
        )
        if chinese:
            start_hour = self._chinese_hour(chinese.group("start"))
            end_hour = self._chinese_hour(chinese.group("end"))
            if start_hour is not None and end_hour is not None:
                return self._normalize_time_interval(start_hour, 0, end_hour, 0, chinese.group(0))
        return {}

    def _normalize_time_interval(
        self,
        start_hour: int,
        start_minute: int,
        end_hour: int,
        end_minute: int,
        raw_text: str,
    ) -> Dict[str, Any]:
        if end_hour <= start_hour and start_hour < 12 and end_hour <= 12:
            end_hour += 12
        return {
            "start_hour": start_hour,
            "start_minute": start_minute,
            "end_hour": end_hour,
            "end_minute": end_minute,
            "start_label": f"{start_hour:02d}:{start_minute:02d}",
            "end_label": f"{end_hour:02d}:{end_minute:02d}",
            "raw_text": raw_text,
        }

    def _chinese_hour(self, text: str) -> int | None:
        digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
        value = str(text or "").strip()
        if not value:
            return None
        if value == "十":
            return 10
        if value.startswith("十"):
            return 10 + digits.get(value[1:], 0)
        if "十" in value:
            left, right = value.split("十", 1)
            return digits.get(left, 0) * 10 + digits.get(right, 0)
        return digits.get(value)


def parse_task_intent(task: Any) -> TaskIntent:
    return TaskIntentParser().parse(task)


__all__ = ["TaskIntentParser", "parse_task_intent"]
