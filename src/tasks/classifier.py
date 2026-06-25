"""Rule-based task classification for chart interaction tasks."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any, Iterable, List

from newAgent.src.rl.schema import ANALYTIC_TASK_TYPES, TaskSpec, default_allowed_skills


class TaskClassifier:
    """Classify chart tasks into runtime levels and allowed skill sets."""

    def __init__(self, *, defer_interaction_strategy: bool = True) -> None:
        self.defer_interaction_strategy = defer_interaction_strategy

    ANALYSIS_TERMS = {
        "analyze",
        "answer",
        "compare",
        "describe",
        "explain",
        "find",
        "highest",
        "identify",
        "interpret",
        "largest",
        "lowest",
        "summarize",
        "smallest",
        "trend",
        "value",
        "what",
        "which",
        "why",
        "densest",
        "分析",
        "回答",
        "比较",
        "描述",
        "解释",
        "判断",
        "趋势",
        "数值",
        "最高",
        "最低",
        "分析",
        "回答",
        "比较",
        "描述",
        "解释",
        "判断",
        "趋势",
        "数值",
        "最高",
        "最低",
        "最大",
        "最小",
        "找出",
        "识别",
        "总结",
    }
    ELEMENT_TERMS = {
        "bar",
        "button",
        "click",
        "dot",
        "export",
        "filter",
        "hover",
        "legend",
        "mark",
        "menu",
        "point",
        "select",
        "tooltip",
        "slider",
        "control",
        "controls",
        "点击",
        "悬停",
        "选择",
        "按钮",
        "图例",
        "点",
        "柱",
        "标记",
        "提示框",
        "菜单",
        "点击",
        "悬停",
        "选择",
        "按钮",
        "图例",
        "点",
        "柱",
        "标记",
        "提示框",
        "菜单",
        "筛选",
        "过滤",
        "滑块",
        "控件",
    }
    REGION_TERMS = {
        "area",
        "bbox",
        "box",
        "brush",
        "cluster",
        "dense",
        "drag",
        "lasso",
        "mask",
        "range",
        "rectangle",
        "region",
        "框选",
        "圈选",
        "刷选",
        "区域",
        "范围",
        "矩形",
        "密集",
        "簇",
        "拖拽",
        "框选",
        "圈选",
        "刷选",
        "区域",
        "范围",
        "矩形",
        "密集",
        "簇",
        "拖拽",
        "拖动",
        "时间段",
        "区间",
    }
    VIEW_TERMS = {
        "navigate",
        "pan",
        "page",
        "scroll",
        "viewport",
        "zoom",
        "滚动",
        "缩放",
        "平移",
        "导航",
        "视图",
        "页面",
        "移到",
        "滚动",
        "缩放",
        "放大",
        "缩小",
        "平移",
        "导航",
        "视图",
        "页面",
        "移到",
        "移动到",
    }
    MULTI_STEP_TERMS = {
        " then ",
        " after ",
        " and then ",
        "first ",
        "next ",
        "然后",
        "之后",
        "先",
        "再",
        "然后",
        "之后",
        "先",
        "再",
        "接着",
    }

    ANALYTIC_PATTERNS = {
        "compare_values": {
            "compare",
            "versus",
            "vs",
            "difference",
            "higher",
            "lower",
            "greater",
            "less",
            "between",
        },
        "discover_distribution": {
            "distribution",
            "spread",
            "density",
            "dense",
            "densest",
            "histogram",
            "category distribution",
        },
        "find_trends": {
            "trend",
            "increase",
            "decrease",
            "rising",
            "falling",
            "over time",
            "time series",
            "temporal",
        },
        "correlate": {
            "correlate",
            "correlation",
            "relationship",
            "related",
            "association",
            "scatter relationship",
        },
        "locate_outliers": {
            "outlier",
            "anomaly",
            "abnormal",
            "unusual",
            "exception",
        },
        "explore_topology": {
            "network",
            "graph",
            "node",
            "edge",
            "path",
            "neighbor",
            "community",
            "topology",
        },
        "part_to_whole": {
            "proportion",
            "percentage",
            "share",
            "ratio",
            "part-to-whole",
        },
        "summarize": {
            "summarize",
            "overview",
            "describe overall",
            "overall",
        },
        "retrieve_value": {
            "value",
            "exact",
            "tooltip",
            "read",
            "retrieve",
            "what is",
        },
        "find_extremum": {
            "highest",
            "lowest",
            "largest",
            "smallest",
            "maximum",
            "minimum",
            "max",
            "min",
            "top",
            "bottom",
        },
        "determine_range": {
            "range",
            "interval",
            "between",
            "from",
            "to",
            "time interval",
        },
        "cluster": {
            "cluster",
            "group",
            "dense points",
            "point cluster",
        },
        "filter_or_select": {
            "filter",
            "select",
            "brush",
            "choose",
            "hide",
            "show only",
        },
        "compute_derived_value": {
            "average",
            "mean",
            "sum",
            "total",
            "count",
            "median",
            "compute",
            "calculate",
        },
    }

    ANALYTIC_PRIORITY = [
        "discover_distribution",
        "find_extremum",
        "compare_values",
        "find_trends",
        "correlate",
        "locate_outliers",
        "cluster",
        "filter_or_select",
        "part_to_whole",
        "determine_range",
        "compute_derived_value",
        "retrieve_value",
        "explore_topology",
        "summarize",
    ]

    def classify(self, task: Any, *, preserve_explicit: bool = True) -> TaskSpec:
        raw_has_level = self._has_explicit_field(task, "task_level")
        raw_has_analytic = self._has_explicit_field(task, "analytic_task_type")
        raw_has_secondary = self._has_explicit_field(task, "secondary_task_types")
        raw_has_forms = self._has_explicit_field(task, "interaction_forms")
        raw_has_skills = self._has_explicit_field(task, "allowed_skills")
        task_spec = TaskSpec.from_input(task)
        inferred_analytic_types = self.infer_analytic_task_types(task_spec.instruction)
        inferred_forms = self.infer_interaction_forms(task_spec.instruction)
        explicit_level = raw_has_level and task_spec.task_level != "unknown"
        explicit_analytic = raw_has_analytic and task_spec.analytic_task_type != "unknown"
        explicit_secondary = raw_has_secondary and bool(task_spec.secondary_task_types)
        explicit_forms = raw_has_forms and bool(task_spec.interaction_forms)
        explicit_skills = raw_has_skills and bool(task_spec.allowed_skills)

        if preserve_explicit and explicit_analytic:
            analytic_task_type = task_spec.analytic_task_type
        else:
            analytic_task_type = inferred_analytic_types[0] if inferred_analytic_types else "unknown"
        if preserve_explicit and explicit_secondary:
            secondary_task_types = list(task_spec.secondary_task_types)
        else:
            secondary_task_types = [
                item for item in inferred_analytic_types[1:]
                if item != analytic_task_type
            ]

        success_type = task_spec.success_type
        legacy_interaction_forms = task_spec.interaction_forms if explicit_forms else inferred_forms
        if not legacy_interaction_forms:
            legacy_interaction_forms = ["analysis"]
        if preserve_explicit and explicit_level and not self.defer_interaction_strategy:
            legacy_task_level = task_spec.task_level
        else:
            legacy_task_level = self.infer_task_level(legacy_interaction_forms, task_spec.instruction)
        if success_type == "general":
            success_type = self.default_success_type(
                legacy_task_level,
                legacy_interaction_forms,
                task_spec.instruction,
            )

        if self.defer_interaction_strategy:
            interaction_forms = ["analysis"]
            task_level = "unknown"
            allowed_skills = (
                task_spec.allowed_skills
                if explicit_skills
                else default_allowed_skills("unknown")
            )
        else:
            interaction_forms = legacy_interaction_forms
            if preserve_explicit and explicit_level:
                task_level = task_spec.task_level
            else:
                task_level = legacy_task_level
            allowed_skills = task_spec.allowed_skills if explicit_skills else default_allowed_skills(task_level)

        metadata = dict(task_spec.metadata)
        metadata.setdefault("task_classifier", {})
        metadata["task_classifier"].update(
            {
                "strategy": "rule_based",
                "inferred_analytic_task_types": list(inferred_analytic_types),
                "inferred_interaction_forms": list(inferred_forms),
                "inferred_task_level": self.infer_task_level(inferred_forms or ["analysis"], task_spec.instruction),
                "legacy_inferred_interaction_forms": list(legacy_interaction_forms),
                "legacy_inferred_task_level": legacy_task_level,
                "legacy_explicit_task_level": task_spec.task_level if explicit_level else "",
                "legacy_explicit_interaction_forms": list(task_spec.interaction_forms) if explicit_forms else [],
                "interaction_strategy_deferred": bool(self.defer_interaction_strategy),
                "decision_agent_owns_tool_choice": bool(self.defer_interaction_strategy),
                "preserved_explicit_analytic_task_type": bool(preserve_explicit and explicit_analytic),
                "preserved_explicit_level": bool(
                    preserve_explicit and explicit_level and not self.defer_interaction_strategy
                ),
            }
        )

        return replace(
            task_spec,
            analytic_task_type=analytic_task_type,
            secondary_task_types=secondary_task_types,
            task_level=task_level,
            interaction_forms=list(interaction_forms),
            allowed_skills=list(allowed_skills),
            success_type=success_type,
            metadata=metadata,
        )

    def infer_interaction_forms(self, instruction: str) -> List[str]:
        text = self._normalize_text(instruction)
        forms: list[str] = []
        if self._is_interval_selection_text(text):
            forms.extend(["view", "element"])
        if self._contains_any(text, self.VIEW_TERMS):
            forms.append("view")
        if self._contains_any(text, self.REGION_TERMS):
            forms.append("region")
        if self._contains_any(text, self.ELEMENT_TERMS):
            forms.append("element")
        if self._contains_any(text, self.ANALYSIS_TERMS) or not forms:
            forms.append("analysis")
        return self._order_forms(forms)

    def infer_analytic_task_types(self, instruction: str) -> List[str]:
        text = self._normalize_text(instruction)
        matched: list[str] = []
        for task_type, terms in self.ANALYTIC_PATTERNS.items():
            if task_type in ANALYTIC_TASK_TYPES and self._contains_any(text, terms):
                matched.append(task_type)
        if self._is_interval_selection_text(text):
            matched = ["filter_or_select", "determine_range"] + matched
        if "brush" in text and "answer" in text:
            matched = ["discover_distribution", "filter_or_select"] + matched
        if not matched and self._contains_any(text, self.ANALYSIS_TERMS):
            matched.append("summarize")
        matched = self._dedupe(matched)
        priority = {task_type: index for index, task_type in enumerate(self.ANALYTIC_PRIORITY)}
        return sorted(matched, key=lambda item: priority.get(item, len(priority)))

    def infer_task_level(self, interaction_forms: Iterable[str], instruction: str = "") -> str:
        forms = set(interaction_forms)
        text = self._normalize_text(instruction)
        has_multi_step_hint = self._contains_any(text, self.MULTI_STEP_TERMS)

        if self._is_interval_selection_text(text):
            return "view_navigation"
        if "view" in forms:
            return "view_navigation"
        if "region" in forms and "element" in forms and self._contains_any(text, {"slider", "control", "controls"}):
            return "element_centric"
        if "region" in forms and "element" in forms:
            return "composed" if has_multi_step_hint else "region_centric"
        if "region" in forms:
            return "region_centric"
        if "element" in forms:
            return "element_centric"
        return "analysis_only"

    def default_success_type(self, task_level: str, interaction_forms: Iterable[str], instruction: str = "") -> str:
        forms = set(interaction_forms)
        text = self._normalize_text(instruction)
        if self._is_interval_selection_text(text):
            return "view_state"
        if task_level == "analysis_only":
            return "answer_quality"
        if "region" in forms and "element" in forms and self._contains_any(text, {"slider", "control", "controls"}):
            return "ui_state_change"
        if "region" in forms:
            return "region_iou"
        if "element" in forms and self._contains_any(text, {"hover", "tooltip", "悬停", "提示框"}):
            return "tooltip_visible"
        if "element" in forms and "view" in forms:
            return "tooltip_visible"
        if "element" in forms:
            return "ui_state_change"
        if task_level == "view_navigation":
            return "view_state"
        return "general"

    def _normalize_text(self, text: str) -> str:
        return f" {str(text or '').strip().lower()} "

    def _contains_any(self, text: str, terms: Iterable[str]) -> bool:
        return any(term in text for term in terms)

    def _has_explicit_field(self, task: Any, field_name: str) -> bool:
        if isinstance(task, dict):
            return field_name in task and task.get(field_name) not in (None, [], "")
        if isinstance(task, TaskSpec):
            value = getattr(task, field_name)
            if field_name == "allowed_skills":
                return bool(value) and value != default_allowed_skills(task.task_level)
            return value not in (None, [], "", "unknown")
        return False

    def _is_interval_selection_text(self, text: str) -> bool:
        interval_terms = {
            "time interval",
            "time range",
            "interval",
            "range",
            "\u65f6\u95f4\u6bb5",
            "\u65f6\u95f4\u533a\u95f4",
            "\u533a\u95f4",
            "\u8303\u56f4",
        }
        select_terms = {"select", "choose", "brush", "\u9009", "\u9009\u51fa", "\u6846\u9009", "\u5237\u9009"}
        has_interval = self._contains_any(text, interval_terms)
        has_select = self._contains_any(text, select_terms)
        has_time_connector = bool(re.search(r"\d{1,2}(?::\d{2})?\s*(?:\u70b9|\u65f6)?\s*(?:\u5230|\u81f3|to|-|~)\s*\d{1,2}", text))
        return has_interval and (has_select or has_time_connector)

    def _dedupe(self, values: Iterable[str]) -> List[str]:
        seen: set[str] = set()
        result: list[str] = []
        for value in values:
            if value not in seen:
                result.append(value)
                seen.add(value)
        return result

    def _order_forms(self, values: Iterable[str]) -> List[str]:
        forms = set(values)
        if "view" in forms:
            order = ["view", "analysis", "region", "element"]
        else:
            order = ["analysis", "region", "element"]
        return [form for form in order if form in forms]


def classify_task_spec(task: Any, *, preserve_explicit: bool = True) -> TaskSpec:
    return TaskClassifier().classify(task, preserve_explicit=preserve_explicit)


__all__ = ["TaskClassifier", "classify_task_spec"]
