"""Deterministic grounding tools for interactive chart targets."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

from newAgent.src.interaction.models import ChartState, GroundingCandidate, InteractionPlan, TaskIntent, VisualScene


COLOR_ALIASES = {
    "red": {"red", "#f00", "#ff0000", "rgb(255,0,0)", "rgb(255, 0, 0)"},
    "blue": {"blue", "#00f", "#0000ff", "rgb(0,0,255)", "rgb(0, 0, 255)"},
    "green": {"green", "#0f0", "#00ff00", "rgb(0,128,0)", "rgb(0, 128, 0)", "rgb(0,255,0)", "rgb(0, 255, 0)"},
    "orange": {"orange"},
    "purple": {"purple", "violet"},
    "yellow": {"yellow", "#ff0", "#ffff00"},
    "black": {"black", "#000", "#000000"},
    "gray": {"gray", "grey"},
}

COLOR_RGB_CENTERS = {
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "green": (0, 128, 0),
    "yellow": (255, 255, 0),
    "orange": (255, 165, 0),
    "purple": (128, 0, 128),
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
}


class GroundingTools:
    """Ground semantic targets to executable bbox/point candidates."""

    def ground(
        self,
        task_intent: TaskIntent | Dict[str, Any],
        chart_state: ChartState | Dict[str, Any],
        *,
        plan: Optional[InteractionPlan | Dict[str, Any]] = None,
        visual_scene: Optional[VisualScene | Dict[str, Any]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
        max_candidates: int = 8,
    ) -> List[GroundingCandidate]:
        intent = self._intent_dict(task_intent)
        state = self._state_dict(chart_state)
        plan_payload = self._plan_dict(plan)
        visual_payload = self._visual_scene_dict(visual_scene)
        candidates: list[GroundingCandidate] = []
        instruction = str(intent.get("instruction", "") or "")
        target_terms = set((intent.get("target_hints") or {}).get("target_terms") or [])
        forms = set(intent.get("interaction_forms") or [])
        colors = list((intent.get("target_hints") or {}).get("colors") or [])
        wants_filter = self._wants_filter(intent)
        primary_skill = str(plan_payload.get("primary_skill") or "")
        if primary_skill == "vision_brush":
            forms.add("region")
        elif primary_skill in {"hover", "click", "drag_control"}:
            forms.add("element")
        elif primary_skill in {"scroll", "zoom", "pan"}:
            forms.add("view")

        candidates.extend(
            self.find_visual_grounding_hints(
                chart_state,
                task_intent=intent,
                visual_scene=visual_payload,
                plan=plan_payload,
                recovery_hints=dict(recovery_hints or {}),
            )
        )

        if "region" in forms or "dense" in target_terms:
            dense = self.find_dense_cluster(chart_state, color=colors[0] if colors else None, instruction=instruction)
            if dense:
                if "region" in forms:
                    dense = self._with_confidence(dense, 0.86, {"priority_reason": "region_interaction_form"})
                candidates.append(dense)
            for color in colors[1:]:
                color_candidate = self.find_color_group(chart_state, color=color, instruction=instruction)
                if color_candidate:
                    if "region" in forms:
                        color_candidate = self._with_confidence(
                            color_candidate,
                            0.84,
                            {"priority_reason": "region_interaction_form"},
                        )
                    candidates.append(color_candidate)

        if "element" in forms or target_terms & {"highest", "peak", "line", "bar", "legend", "filter", "tooltip", "button"}:
            control_target = self.find_control_target(chart_state, instruction=instruction, task_intent=intent)
            if control_target:
                candidates.append(control_target)
            legend = self.find_legend_item(chart_state, instruction=instruction)
            cleanup_legend = self.find_unexpected_hidden_legend(chart_state, intent)
            if wants_filter and cleanup_legend:
                candidates.append(
                    self._with_confidence(
                        cleanup_legend,
                        0.96,
                        {"priority_reason": "clear_unexpected_filter_state"},
                    )
                )
            legend_filter_done = bool(legend and self._legend_filter_already_applied(chart_state, legend))
            if wants_filter and legend and not legend_filter_done:
                candidates.append(
                    self._with_confidence(
                        legend,
                        0.94,
                        {
                            "priority_reason": "filter_or_legend_subgoal_not_yet_satisfied",
                            "filter_already_applied": False,
                        },
                    )
                )
            line_peak = self.find_line_peak(
                chart_state,
                instruction=instruction,
                target_terms=target_terms,
            )
            if line_peak:
                candidates.append(line_peak)
            bar_target = self.find_bar_target(
                chart_state,
                instruction=instruction,
                target_terms=target_terms,
            )
            if bar_target:
                candidates.append(bar_target)
            highest = self.find_highest_point(chart_state, instruction=instruction)
            if highest:
                candidates.append(highest)
            if legend and not legend_filter_done and wants_filter:
                candidates.append(legend)

        if "view" in forms:
            candidates.append(self.find_view_navigation(chart_state, instruction=intent.get("instruction", "")))

        if not candidates and state.get("chart_bbox"):
            candidates.append(
                GroundingCandidate(
                    candidate_id="main_chart",
                    target_type="chart_region",
                    description="main chart region",
                    bbox=list(state["chart_bbox"]),
                    coordinate_space="screen_px",
                    required_skill="vision_analyze",
                    confidence=0.35,
                    evidence={"fallback": True},
                    source="chart_bbox",
                )
            )
        ranked = self._rank_candidates(
            self._dedupe_candidates(candidates),
            plan=plan_payload,
            task_intent=intent,
        )
        return ranked[:max_candidates]

    def find_dense_cluster(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        color: Optional[str] = None,
        instruction: str = "",
        window_size: float = 96.0,
        min_points: int = 2,
    ) -> Optional[GroundingCandidate]:
        marks = [mark for mark in self._marks(chart_state) if self._is_visible_interaction_mark(mark)]
        marks = self._filter_marks_for_instruction(marks, instruction)
        if color:
            marks = [mark for mark in marks if self._matches_color(mark, color)]
        points = [(mark, self._center(mark)) for mark in marks]
        points = [(mark, point) for mark, point in points if point]
        if len(points) < min_points:
            return None

        best_group: list[tuple[dict[str, Any], list[float]]] = []
        best_score = (-1, 0.0)
        half = window_size / 2.0
        for _, seed in points:
            group = [
                (mark, point)
                for mark, point in points
                if abs(point[0] - seed[0]) <= half and abs(point[1] - seed[1]) <= half
            ]
            if len(group) < min_points:
                continue
            bbox = self._union_mark_bbox(group)
            area = max(1.0, (bbox[2] - bbox[0]) * (bbox[3] - bbox[1]))
            score = (len(group), -area)
            if score > best_score:
                best_score = score
                best_group = group

        if not best_group:
            return None
        bbox = self._pad_bbox(self._union_mark_bbox(best_group), 8.0)
        color_desc = f"_{color}" if color else ""
        return GroundingCandidate(
            candidate_id=f"dense{color_desc}_cluster",
            target_type="region",
            description=f"densest {color or ''} mark cluster".replace("  ", " ").strip(),
            bbox=bbox,
            point=self._bbox_center(bbox),
            coordinate_space="screen_px",
            required_skill="vision_brush",
            confidence=min(0.95, 0.45 + 0.08 * len(best_group)),
            evidence={
                "strategy": "sliding_window_density",
                "color": color,
                "mark_count": len(best_group),
                "window_size": window_size,
            },
            source="GroundingTools.find_dense_cluster",
        )

    def find_color_group(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        color: str,
        instruction: str = "",
    ) -> Optional[GroundingCandidate]:
        marks = [
            mark
            for mark in self._marks(chart_state)
            if self._is_visible_interaction_mark(mark) and self._matches_color(mark, color)
        ]
        marks = self._filter_marks_for_instruction(marks, instruction)
        if not marks:
            return None
        group = [(mark, self._center(mark)) for mark in marks if self._center(mark)]
        if not group:
            return None
        bbox = self._pad_bbox(self._union_mark_bbox(group), 8.0)
        return GroundingCandidate(
            candidate_id=f"{color}_group",
            target_type="region",
            description=f"{color} visual group",
            bbox=bbox,
            point=self._bbox_center(bbox),
            coordinate_space="screen_px",
            required_skill="vision_brush",
            confidence=min(0.9, 0.35 + 0.05 * len(group)),
            evidence={"strategy": "color_group", "color": color, "mark_count": len(group)},
            source="GroundingTools.find_color_group",
        )

    def find_highest_point(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        instruction: str = "",
    ) -> Optional[GroundingCandidate]:
        marks = [
            mark
            for mark in self._marks(chart_state)
            if self._center(mark) and self._is_visible_interaction_mark(mark)
        ]
        marks = self._filter_marks_for_instruction(marks, instruction)
        if not marks:
            return None
        mark = min(marks, key=lambda item: self._center(item)[1])
        bbox = self._bbox(mark)
        point = self._center(mark)
        return GroundingCandidate(
            candidate_id=f"highest_{mark.get('id', 'mark')}",
            target_type="element",
            description="highest visual mark by screen y-coordinate",
            bbox=self._pad_bbox(bbox, 4.0) if bbox else None,
            point=point,
            coordinate_space="screen_px",
            required_skill="hover",
            confidence=0.65,
            evidence={"strategy": "min_screen_y", "mark": dict(mark)},
            source="GroundingTools.find_highest_point",
        )

    def find_line_peak(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        instruction: str = "",
        target_terms: Optional[set[str]] = None,
    ) -> Optional[GroundingCandidate]:
        state = self._state_dict(chart_state)
        chart_type = str(state.get("chart_type") or "").lower()
        target_terms = set(target_terms or [])
        if "line" not in chart_type and not (target_terms & {"line", "peak"}):
            return None
        explicit_line = "line" in self._label_tokens(instruction) or "lines" in self._label_tokens(instruction)
        if "line" not in chart_type and "peak" not in target_terms and not explicit_line:
            return None

        point_marks = [
            mark
            for mark in self._marks(chart_state)
            if str(mark.get("type") or "").lower() in {"circle", "ellipse", "rect", "path"}
            and self._center(mark)
            and self._is_visible_interaction_mark(mark)
        ]
        point_marks = self._filter_marks_for_instruction(point_marks, instruction)
        if not point_marks:
            return None

        instruction_text = str(instruction or "").lower()
        wants_lowest = "lowest" in target_terms or "minimum" in instruction_text or "valley" in instruction_text
        if wants_lowest:
            mark = min(point_marks, key=lambda item: self._line_extrema_score(item, peak=False))
        else:
            mark = max(point_marks, key=lambda item: self._line_extrema_score(item, peak=True))

        bbox = self._bbox(mark)
        point = self._line_extrema_point(mark, peak=not wants_lowest) or self._center(mark)
        return GroundingCandidate(
            candidate_id=f"line_peak_{mark.get('id', 'mark')}",
            target_type="element",
            description="line chart peak point",
            bbox=self._pad_bbox(bbox, 5.0) if bbox else None,
            point=point,
            coordinate_space="screen_px",
            required_skill="hover",
            confidence=0.82,
            evidence={
                "strategy": "line_peak",
                "chart_type": chart_type,
                "mark": dict(mark),
            },
            source="GroundingTools.find_line_peak",
        )

    def find_bar_target(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        instruction: str = "",
        target_terms: Optional[set[str]] = None,
    ) -> Optional[GroundingCandidate]:
        state = self._state_dict(chart_state)
        chart_type = str(state.get("chart_type") or "").lower()
        target_terms = set(target_terms or [])
        if "bar" not in chart_type and "bar" not in target_terms:
            return None

        bars = [
            mark
            for mark in self._marks(chart_state)
            if str(mark.get("type") or "").lower() == "rect" and self._is_visible_interaction_mark(mark)
        ]
        bars = [mark for mark in bars if self._bbox(mark)]
        bars = self._filter_marks_for_instruction(bars, instruction)
        if not bars:
            return None

        instruction_text = str(instruction or "").lower()
        if "lowest" in target_terms or "smallest" in target_terms or "minimum" in instruction_text:
            mark = min(bars, key=lambda item: self._bar_height(item))
        elif "highest" in target_terms or "largest" in instruction_text or "tallest" in instruction_text:
            mark = max(bars, key=lambda item: self._bar_height(item))
        else:
            mark = bars[0]

        bbox = self._bbox(mark)
        point = self._bbox_center(bbox)
        required_skill = "click" if self._prefers_click(instruction_text) else "hover"
        return GroundingCandidate(
            candidate_id=f"bar_{mark.get('id', 'mark')}",
            target_type="element",
            description="bar chart target",
            bbox=self._pad_bbox(bbox, 3.0) if bbox else None,
            point=point,
            coordinate_space="screen_px",
            required_skill=required_skill,
            confidence=0.78,
            evidence={
                "strategy": "bar_target",
                "chart_type": chart_type,
                "required_skill_reason": "click_intent" if required_skill == "click" else "hover_or_tooltip_intent",
                "mark": dict(mark),
            },
            source="GroundingTools.find_bar_target",
        )

    def find_legend_item(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        instruction: str = "",
    ) -> Optional[GroundingCandidate]:
        state = self._state_dict(chart_state)
        legends = list(state.get("legends") or [])
        if not legends:
            return None
        text = str(instruction or "").lower()
        instruction_tokens = self._label_tokens(text)
        target_series = self._filter_series(text)
        matched = None
        best_score = 0
        for item in legends:
            label = str(item.get("text") or item.get("name") or "").lower()
            label_tokens = self._label_tokens(label) - {"legend", "item", "series"}
            score = len(label_tokens & instruction_tokens)
            item_series = self._legend_item_series(item)
            if target_series and item_series and item_series == target_series:
                score += 6
            if label and label in text:
                score += 3
            if score > best_score:
                matched = item
                best_score = score
            elif matched is None and label:
                matched = item
        matched = matched or legends[0]
        confidence = 0.84 if ("legend" in text or "filter" in text or best_score > 0) else 0.55
        return self._legend_candidate(
            matched,
            match_score=best_score,
            strategy="legend_text_match",
            confidence=confidence,
        )

    def find_control_target(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        instruction: str = "",
        task_intent: Optional[TaskIntent | Dict[str, Any]] = None,
    ) -> Optional[GroundingCandidate]:
        if task_intent is not None and self._expected_control_state_satisfied(chart_state, task_intent):
            return None
        state = self._state_dict(chart_state)
        controls = [dict(item) for item in state.get("controls") or [] if self._bbox(item)]
        if not controls:
            return None
        text = str(instruction or "").lower()
        instruction_tokens = self._label_tokens(text)
        explicit_control_task = bool(
            instruction_tokens
            & {
                "button",
                "buttons",
                "control",
                "controls",
                "filter",
                "toggle",
                "menu",
                "dropdown",
                "slider",
                "select",
                "choose",
                "press",
                "click",
            }
        )
        matched: Optional[Dict[str, Any]] = None
        best_score = 0
        for item in controls:
            label = self._control_label(item)
            label_tokens = self._label_tokens(label) - {"button", "control", "filter", "select"}
            control_type = str(item.get("type") or item.get("role") or "").lower()
            value = self._control_value(item).lower()
            score = len(label_tokens & instruction_tokens)
            if label and label in text:
                score += 4
            if control_type and control_type in instruction_tokens:
                score += 2
            if value and value in text:
                score += 3
            if score > best_score:
                matched = item
                best_score = score
        if matched is None:
            if not explicit_control_task:
                return None
            matched = controls[0]
        elif best_score <= 0 and not explicit_control_task:
            return None
        drag_params = self._control_drag_params(matched, instruction)
        return self._control_candidate(
            matched,
            match_score=best_score,
            confidence=0.9 if best_score > 0 else 0.64,
            drag_params=drag_params,
        )

    def find_unexpected_hidden_legend(
        self,
        chart_state: ChartState | Dict[str, Any],
        task_intent: TaskIntent | Dict[str, Any],
    ) -> Optional[GroundingCandidate]:
        expected_hidden = self._expected_hidden_series(task_intent)
        if expected_hidden is None:
            return None
        hidden = self._hidden_series(chart_state)
        unexpected = sorted(hidden - expected_hidden)
        if not unexpected:
            return None
        target_series = unexpected[0]
        state = self._state_dict(chart_state)
        for item in state.get("legends") or []:
            if self._legend_item_series(item) == target_series:
                candidate = self._legend_candidate(
                    item,
                    match_score=10,
                    strategy="clear_unexpected_filter_state",
                    confidence=0.92,
                )
                candidate.description = f"clear unexpected hidden series: {target_series}"
                candidate.evidence = {
                    **dict(candidate.evidence or {}),
                    "expected_hidden_series": sorted(expected_hidden),
                    "unexpected_hidden_series": unexpected,
                    "target_series": target_series,
                }
                return candidate
        return None

    def _legend_candidate(
        self,
        matched: Dict[str, Any],
        *,
        match_score: int,
        strategy: str,
        confidence: float,
    ) -> GroundingCandidate:
        bbox = self._bbox(matched)
        label = str(matched.get("text") or matched.get("name") or "legend").strip()
        return GroundingCandidate(
            candidate_id=f"legend_{self._candidate_slug(label)}",
            target_type="element",
            description=f"legend item candidate: {label}",
            bbox=bbox,
            point=self._center(matched) or (self._bbox_center(bbox) if bbox else None),
            coordinate_space="screen_px",
            required_skill="click",
            confidence=confidence,
            evidence={"strategy": strategy, "legend": dict(matched), "match_score": match_score},
            source="GroundingTools.find_legend_item",
        )

    def _control_candidate(
        self,
        matched: Dict[str, Any],
        *,
        match_score: int,
        confidence: float,
        drag_params: Optional[Dict[str, Any]] = None,
    ) -> GroundingCandidate:
        bbox = self._bbox(matched)
        label = self._control_label(matched) or str(matched.get("type") or "control")
        control_type = str(matched.get("type") or matched.get("role") or "control")
        required_skill = "drag_control" if drag_params else "click"
        evidence = {"strategy": "control_text_match", "control": dict(matched), "match_score": match_score}
        if drag_params:
            evidence["drag_params"] = dict(drag_params)
        return GroundingCandidate(
            candidate_id=f"control_{self._candidate_slug(label or control_type)}",
            target_type="control",
            description=f"{control_type} control candidate: {label}".strip(),
            bbox=bbox,
            point=self._center(matched) or (self._bbox_center(bbox) if bbox else None),
            coordinate_space="screen_px",
            required_skill=required_skill,
            confidence=confidence,
            evidence=evidence,
            source="GroundingTools.find_control_target",
        )

    def find_view_navigation(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        instruction: str = "",
    ) -> GroundingCandidate:
        state = self._state_dict(chart_state)
        text = str(instruction or "").lower()
        skill = "scroll"
        params: Dict[str, Any] = {"direction": self._direction_from_text(text, default="down")}
        if "zoom" in text:
            skill = "zoom"
            params = {"scale": 0.8 if "out" in text else 1.2}
        elif "pan" in text:
            skill = "pan"
            params = {"direction": self._direction_from_text(text, default="right")}
        return GroundingCandidate(
            candidate_id=f"viewport_{skill}",
            target_type="viewport",
            description=f"viewport {skill} target",
            required_skill=skill,
            confidence=0.45 if skill != "scroll" else 0.4,
            evidence={
                "chart_bbox": state.get("chart_bbox"),
                "navigation_params": params,
                "strategy": "instruction_view_navigation",
            },
            source="GroundingTools.find_view_navigation",
        )

    def find_visual_grounding_hints(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        task_intent: Dict[str, Any],
        visual_scene: Dict[str, Any],
        plan: Dict[str, Any],
        recovery_hints: Dict[str, Any],
    ) -> List[GroundingCandidate]:
        candidates: list[GroundingCandidate] = []
        hints = list(visual_scene.get("target_grounding_hints") or [])
        for index, hint in enumerate(hints):
            if not isinstance(hint, dict):
                continue
            if str(hint.get("target_type") or "") == "time_interval":
                candidate = self._time_interval_candidate(
                    chart_state,
                    task_intent=task_intent,
                    visual_scene=visual_scene,
                    hint=hint,
                    plan=plan,
                    index=index,
                )
                if candidate is not None:
                    candidates.append(candidate)
        return candidates

    def _marks(self, chart_state: ChartState | Dict[str, Any]) -> List[Dict[str, Any]]:
        state = self._state_dict(chart_state)
        return [dict(item) for item in state.get("marks") or []]

    def _intent_dict(self, task_intent: TaskIntent | Dict[str, Any]) -> Dict[str, Any]:
        return task_intent.to_dict() if isinstance(task_intent, TaskIntent) else dict(task_intent or {})

    def _state_dict(self, chart_state: ChartState | Dict[str, Any]) -> Dict[str, Any]:
        return chart_state.to_dict() if isinstance(chart_state, ChartState) else dict(chart_state or {})

    def _plan_dict(self, plan: Optional[InteractionPlan | Dict[str, Any]]) -> Dict[str, Any]:
        if plan is None:
            return {}
        return plan.to_dict() if isinstance(plan, InteractionPlan) else dict(plan or {})

    def _visual_scene_dict(self, visual_scene: Optional[VisualScene | Dict[str, Any]]) -> Dict[str, Any]:
        if visual_scene is None:
            return {}
        return visual_scene.to_dict() if isinstance(visual_scene, VisualScene) else dict(visual_scene or {})

    def _time_interval_candidate(
        self,
        chart_state: ChartState | Dict[str, Any],
        *,
        task_intent: Dict[str, Any],
        visual_scene: Dict[str, Any],
        hint: Dict[str, Any],
        plan: Dict[str, Any],
        index: int,
    ) -> Optional[GroundingCandidate]:
        interval = dict(hint.get("time_interval") or (task_intent.get("target_hints") or {}).get("time_interval") or {})
        if not interval:
            return None
        start_minutes = self._interval_minutes(interval, "start")
        end_minutes = self._interval_minutes(interval, "end")
        if start_minutes is None or end_minutes is None:
            return None
        if end_minutes <= start_minutes:
            end_minutes += 12 * 60
        state = self._state_dict(chart_state)
        chart_bbox = self._bbox({"bbox": state.get("chart_bbox")})
        if not chart_bbox:
            return None
        required_skill = self._visual_hint_skill(hint, plan)
        range_bbox = self._range_selector_bbox(visual_scene)
        x_start = None
        x_end = None
        if required_skill == "drag_control" and range_bbox:
            x_start = self._data_zoom_x_for_time_minutes(chart_state, start_minutes, range_bbox)
            x_end = self._data_zoom_x_for_time_minutes(chart_state, end_minutes, range_bbox)
        if x_start is None or x_end is None:
            x_start = self._x_for_time_minutes(chart_state, start_minutes)
            x_end = self._x_for_time_minutes(chart_state, end_minutes)
        if x_start is None or x_end is None:
            return None
        start_x, end_x = sorted([x_start, x_end])
        if required_skill == "drag_control" and range_bbox:
            y = (range_bbox[1] + range_bbox[3]) / 2.0
            bbox = [start_x, range_bbox[1], end_x, range_bbox[3]]
            drag_params = {
                "start_point": [start_x, y],
                "end_point": [end_x, y],
                "mode": "range_select",
                "target_value": {
                    "start": interval.get("start_label"),
                    "end": interval.get("end_label"),
                    "tolerance_minutes": 5,
                    "use_utc": self._chart_uses_utc(chart_state),
                },
            }
            target_type = "time_interval_control"
        else:
            y1 = chart_bbox[1] + 8.0
            y2 = chart_bbox[3] - 8.0
            bbox = [start_x, y1, end_x, y2]
            drag_params = {}
            required_skill = "vision_brush"
            target_type = "time_interval_region"
        confidence = max(float(hint.get("confidence") or 0.0), 0.76 if range_bbox else 0.68)
        return GroundingCandidate(
            candidate_id=f"visual_time_interval_{index}",
            target_type=target_type,
            description=str(hint.get("description") or f"{interval.get('start_label')} to {interval.get('end_label')} interval"),
            bbox=[float(value) for value in bbox],
            point=self._bbox_center([float(value) for value in bbox]),
            coordinate_space="screen_px",
            required_skill=required_skill,
            confidence=confidence,
            evidence={
                "strategy": "visual_time_interval_grounding",
                "time_interval": interval,
                "x_start": start_x,
                "x_end": end_x,
                "chart_bbox": chart_bbox,
                "visual_hint": dict(hint),
                "drag_params": drag_params,
            },
            source="GroundingTools.find_visual_grounding_hints",
        )

    def _visual_hint_skill(self, hint: Dict[str, Any], plan: Dict[str, Any]) -> str:
        allowed = set(plan.get("allowed_skills") or [])
        hinted = str(hint.get("required_skill") or "")
        if hinted and (not allowed or hinted in allowed):
            return hinted
        primary = str(plan.get("primary_skill") or "")
        if primary and (not allowed or primary in allowed):
            return primary
        if "drag_control" in allowed:
            return "drag_control"
        return "vision_brush"

    def _range_selector_bbox(self, visual_scene: Dict[str, Any]) -> Optional[List[float]]:
        layout = dict(visual_scene.get("layout") or {})
        selector = dict(layout.get("range_selector") or {})
        return self._bbox(selector)

    def _data_zoom_x_for_time_minutes(
        self,
        chart_state: ChartState | Dict[str, Any],
        target_minutes: int,
        range_bbox: List[float],
    ) -> Optional[float]:
        state = self._state_dict(chart_state)
        domain = (state.get("axis_domains") or {}).get("x")
        if not isinstance(domain, (list, tuple)) or len(domain) < 2:
            return None
        try:
            start_value = float(domain[0])
            end_value = float(domain[-1])
        except (TypeError, ValueError):
            return None
        if end_value <= start_value:
            return None
        target_value = self._timestamp_for_minutes(start_value, target_minutes, use_utc=self._chart_uses_utc(chart_state))
        if target_value is None:
            return None
        ratio = (target_value - start_value) / (end_value - start_value)
        ratio = max(0.0, min(1.0, ratio))
        return float(range_bbox[0]) + ratio * (float(range_bbox[2]) - float(range_bbox[0]))

    def _chart_uses_utc(self, chart_state: ChartState | Dict[str, Any]) -> bool:
        state = self._state_dict(chart_state)
        return bool(
            ((state.get("metadata") or {}).get("probe_metadata") or {})
            .get("option_summary", {})
            .get("use_utc")
        )

    def _timestamp_for_minutes(self, reference_timestamp_ms: float, minutes: int, *, use_utc: bool = False) -> Optional[float]:
        try:
            dt = (
                datetime.fromtimestamp(reference_timestamp_ms / 1000.0, tz=timezone.utc)
                if use_utc
                else datetime.fromtimestamp(reference_timestamp_ms / 1000.0)
            )
        except (OSError, OverflowError, ValueError):
            return None
        hour = int(minutes // 60)
        minute = int(minutes % 60)
        second = int(round((minutes - int(minutes)) * 60))
        target = dt.replace(hour=hour, minute=minute, second=second, microsecond=0)
        return target.timestamp() * 1000.0

    def _interval_minutes(self, interval: Dict[str, Any], prefix: str) -> Optional[int]:
        hour = interval.get(f"{prefix}_hour")
        minute = interval.get(f"{prefix}_minute", 0)
        if hour is None:
            label = str(interval.get(f"{prefix}_label") or "")
            parsed = self._time_text_minutes(label)
            return parsed
        try:
            return int(hour) * 60 + int(minute or 0)
        except (TypeError, ValueError):
            return None

    def _x_for_time_minutes(self, chart_state: ChartState | Dict[str, Any], target_minutes: int) -> Optional[float]:
        use_utc = self._chart_uses_utc(chart_state)
        samples: list[tuple[int, float]] = []
        for mark in self._marks(chart_state):
            center = self._center(mark)
            if not center:
                continue
            minutes = self._mark_time_minutes(mark, use_utc=use_utc)
            if minutes is None:
                continue
            samples.append((minutes, float(center[0])))
        if not samples:
            return None
        samples.sort(key=lambda item: item[0])
        # Preserve the visual compressed axis: if 11:30->13:30 is a break, there
        # are no samples in between, so interpolation occurs between rendered points.
        if target_minutes <= samples[0][0]:
            return samples[0][1]
        if target_minutes >= samples[-1][0]:
            return samples[-1][1]
        for (left_minutes, left_x), (right_minutes, right_x) in zip(samples, samples[1:]):
            if left_minutes == target_minutes:
                return left_x
            if right_minutes == target_minutes:
                return right_x
            if left_minutes < target_minutes < right_minutes:
                ratio = (target_minutes - left_minutes) / max(1, right_minutes - left_minutes)
                return left_x + (right_x - left_x) * ratio
        closest = min(samples, key=lambda item: abs(item[0] - target_minutes))
        return closest[1]

    def _mark_time_minutes(self, mark: Dict[str, Any], *, use_utc: bool = False) -> Optional[int]:
        data = dict(mark.get("data") or {})
        values = [
            data.get("raw_x"),
            data.get("x"),
            data.get("label"),
            mark.get("text"),
            mark.get("id"),
        ]
        for value in values:
            minutes = self._value_time_minutes(value, use_utc=use_utc)
            if minutes is not None:
                return minutes
        return None

    def _value_time_minutes(self, value: Any, *, use_utc: bool = False) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, (int, float)):
            number = float(value)
            if 0 <= number <= 24:
                return int(number * 60)
            if number > 1_000_000_000_000:
                return self._datetime_minutes(number / 1000.0, use_utc=use_utc)
            if number > 1_000_000_000:
                return self._datetime_minutes(number, use_utc=use_utc)
            return None
        text = str(value or "")
        minutes = self._time_text_minutes(text)
        if minutes is not None:
            return minutes
        return None

    def _time_text_minutes(self, text: str) -> Optional[int]:
        match = re.search(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)", str(text or ""))
        if match:
            return int(match.group(1)) * 60 + int(match.group(2))
        match = re.search(r"(?<!\d)([01]?\d|2[0-3])(?:\u70b9|\u65f6)(?!\d)", str(text or ""))
        if match:
            return int(match.group(1)) * 60
        return None

    def _datetime_minutes(self, timestamp: float, *, use_utc: bool = False) -> Optional[int]:
        try:
            dt = datetime.fromtimestamp(timestamp, tz=timezone.utc) if use_utc else datetime.fromtimestamp(timestamp)
        except (OSError, OverflowError, ValueError):
            return None
        return dt.hour * 60 + dt.minute

    def _matches_color(self, mark: Dict[str, Any], color: str) -> bool:
        requested = str(color or "").strip().lower()
        aliases = COLOR_ALIASES.get(requested, {requested})
        values = {
            str(mark.get("fill") or "").strip().lower(),
            str(mark.get("stroke") or "").strip().lower(),
        }
        if values & aliases:
            return True
        target_rgb = self._target_rgb(requested, aliases)
        if target_rgb is None:
            return False
        return any(self._is_close_rgb(self._parse_rgb(value), target_rgb) for value in values)

    def _target_rgb(self, requested: str, aliases: Iterable[str]) -> Optional[tuple[int, int, int]]:
        if requested in COLOR_RGB_CENTERS:
            return COLOR_RGB_CENTERS[requested]
        for alias in aliases:
            rgb = self._parse_rgb(str(alias or "").strip().lower())
            if rgb is not None:
                return rgb
        return None

    def _parse_rgb(self, value: str) -> Optional[tuple[int, int, int]]:
        text = str(value or "").strip().lower()
        if text in COLOR_RGB_CENTERS:
            return COLOR_RGB_CENTERS[text]
        if re.fullmatch(r"#[0-9a-f]{3}", text):
            return tuple(int(channel * 2, 16) for channel in text[1:])  # type: ignore[return-value]
        if re.fullmatch(r"#[0-9a-f]{6}", text):
            return (
                int(text[1:3], 16),
                int(text[3:5], 16),
                int(text[5:7], 16),
            )
        match = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", text)
        if not match:
            return None
        channels = tuple(max(0, min(255, int(value))) for value in match.groups())
        return channels  # type: ignore[return-value]

    def _is_close_rgb(
        self,
        value: Optional[tuple[int, int, int]],
        target: tuple[int, int, int],
    ) -> bool:
        if value is None:
            return False
        deltas = [abs(value[index] - target[index]) for index in range(3)]
        return max(deltas) <= 80 and sum(deltas) <= 140

    def _wants_filter(self, intent: Dict[str, Any]) -> bool:
        target_terms = set((intent.get("target_hints") or {}).get("target_terms") or [])
        text = str(intent.get("instruction") or "").lower()
        if target_terms & {"filter", "legend"}:
            return True
        sequence = list((intent.get("metadata") or {}).get("interaction_sequence") or [])
        return any(str(item.get("action") or "") == "filter" for item in sequence) or "legend" in text

    def _is_visible_interaction_mark(self, mark: Dict[str, Any]) -> bool:
        if not self._is_visible_mark(mark):
            return False
        tag = str(mark.get("type") or "").lower()
        if tag == "text":
            return False
        data = dict(mark.get("data") or {})
        role = str(data.get("role") or "").lower()
        if role in {"legend", "axis", "label", "text"}:
            return False
        fill = str(mark.get("fill") or "").strip().lower()
        stroke = str(mark.get("stroke") or "").strip().lower()
        if tag == "rect" and role != "mark" and fill in {"", "none", "transparent"}:
            return False
        if fill in {"none", "transparent"} and stroke in {"", "none", "transparent"}:
            return False
        return True

    def _is_visible_mark(self, mark: Dict[str, Any]) -> bool:
        selected = str(mark.get("selected") or "").strip().lower()
        if selected in {"filtered", "hidden", "disabled", "inactive"}:
            return False
        data = dict(mark.get("data") or {})
        filtered = data.get("filtered")
        if filtered is True or str(filtered).strip().lower() == "true":
            return False
        visible = data.get("visible")
        if visible is False or str(visible).lower() == "false":
            return False
        opacity = mark.get("opacity")
        if opacity not in {None, ""}:
            try:
                if float(opacity) <= 0.2:
                    return False
            except (TypeError, ValueError):
                pass
        return True

    def _legend_filter_already_applied(
        self,
        chart_state: ChartState | Dict[str, Any],
        candidate: GroundingCandidate,
    ) -> bool:
        series = self._candidate_series(candidate)
        if not series:
            return False
        hidden = self._hidden_series(chart_state)
        return series.lower() in hidden

    def _candidate_series(self, candidate: GroundingCandidate) -> str:
        evidence = dict(candidate.evidence or {})
        legend = dict(evidence.get("legend") or {})
        data = dict(legend.get("data") or {})
        series = data.get("series")
        if series:
            return str(series).strip()
        label = str(legend.get("text") or legend.get("name") or candidate.description or "")
        match = re.findall(r"\bseries\s+([a-zA-Z0-9_-]+)\b", label, flags=re.IGNORECASE)
        if match:
            return match[-1]
        tokens = self._label_token_list(label)
        return tokens[-1] if tokens else ""

    def _legend_item_series(self, item: Dict[str, Any]) -> str:
        data = dict(item.get("data") or {})
        series = data.get("series")
        if series:
            return str(series).strip().lower()
        text = str(item.get("text") or item.get("name") or "")
        matches = re.findall(r"\bseries\s+([a-zA-Z0-9_-]+)\b", text, flags=re.IGNORECASE)
        return matches[-1].strip().lower() if matches else ""

    def _hidden_series(self, chart_state: ChartState | Dict[str, Any]) -> set[str]:
        state = self._state_dict(chart_state)
        metadata = dict(state.get("metadata") or {})
        probe_summary = dict(metadata.get("probe_summary") or {})
        control_state = (
            metadata.get("control_state")
            or probe_summary.get("control_state")
            or state.get("control_state")
            or {}
        )
        if not isinstance(control_state, dict):
            return set()
        hidden = control_state.get("hiddenSeries") or control_state.get("hidden_series") or []
        if isinstance(hidden, str):
            hidden = [hidden]
        return {str(item).strip().lower() for item in hidden if str(item).strip()}

    def _expected_control_state_satisfied(
        self,
        chart_state: ChartState | Dict[str, Any],
        task_intent: TaskIntent | Dict[str, Any],
    ) -> bool:
        expected = self._expected_control_state(task_intent)
        if not expected:
            return False
        actual = self._control_state(chart_state)
        return self._matches_expected_state(actual, expected)

    def _expected_control_state(self, task_intent: TaskIntent | Dict[str, Any]) -> Dict[str, Any]:
        intent = self._intent_dict(task_intent)
        task_spec = dict((intent.get("metadata") or {}).get("task_spec") or {})
        ground_truth = dict(task_spec.get("ground_truth") or {})
        control_state = ground_truth.get("control_state")
        return dict(control_state) if isinstance(control_state, dict) else {}

    def _control_state(self, chart_state: ChartState | Dict[str, Any]) -> Any:
        state = self._state_dict(chart_state)
        metadata = dict(state.get("metadata") or {})
        probe_summary = dict(metadata.get("probe_summary") or {})
        return (
            metadata.get("control_state")
            or probe_summary.get("control_state")
            or state.get("control_state")
            or {}
        )

    def _matches_expected_state(self, actual: Any, expected: Dict[str, Any]) -> bool:
        if not isinstance(actual, dict):
            return False
        for key, expected_value in expected.items():
            if key not in actual:
                return False
            actual_value = actual.get(key)
            if isinstance(expected_value, dict):
                if not self._matches_expected_state(actual_value, expected_value):
                    return False
                continue
            if isinstance(expected_value, list):
                if not isinstance(actual_value, list):
                    return False
                if sorted(str(item) for item in actual_value) != sorted(str(item) for item in expected_value):
                    return False
                continue
            if actual_value != expected_value:
                return False
        return True

    def _expected_hidden_series(self, task_intent: TaskIntent | Dict[str, Any]) -> Optional[set[str]]:
        intent = self._intent_dict(task_intent)
        task_spec = dict((intent.get("metadata") or {}).get("task_spec") or {})
        ground_truth = dict(task_spec.get("ground_truth") or {})
        control_state = dict(ground_truth.get("control_state") or {})
        if "hiddenSeries" not in control_state and "hidden_series" not in control_state:
            return None
        hidden = control_state.get("hiddenSeries") or control_state.get("hidden_series") or []
        if isinstance(hidden, str):
            hidden = [hidden]
        return {str(item).strip().lower() for item in hidden if str(item).strip()}

    def _instruction_series(self, instruction: str) -> str:
        matches = re.findall(r"\bseries\s+([a-zA-Z0-9_-]+)\b", str(instruction or ""), flags=re.IGNORECASE)
        return matches[-1].strip().lower() if matches else ""

    def _instruction_panel(self, instruction: str) -> str:
        matches = re.findall(r"\b(?:panel|subplot|subchart|view)\s+([a-zA-Z0-9_-]+)\b", str(instruction or ""), flags=re.IGNORECASE)
        return self._normalize_panel(matches[-1]) if matches else ""

    def _filter_marks_for_instruction(
        self,
        marks: List[Dict[str, Any]],
        instruction: str,
        *,
        use_series: bool = True,
        use_panel: bool = True,
    ) -> List[Dict[str, Any]]:
        filtered = list(marks)
        if use_panel:
            panel = self._instruction_panel(instruction)
            if panel:
                panel_marks = [mark for mark in filtered if self._mark_matches_panel(mark, panel)]
                if panel_marks:
                    filtered = panel_marks
        if use_series:
            series = self._instruction_series(instruction)
            if series:
                series_marks = [mark for mark in filtered if self._mark_matches_series(mark, series)]
                if series_marks:
                    filtered = series_marks
        return filtered

    def _filter_series(self, instruction: str) -> str:
        matches = re.findall(r"\bseries\s+([a-zA-Z0-9_-]+)\b", str(instruction or ""), flags=re.IGNORECASE)
        return matches[0].strip().lower() if matches else ""

    def _control_label(self, item: Dict[str, Any]) -> str:
        for key in ("name", "text", "label", "aria_label", "id"):
            value = str(item.get(key) or "").strip()
            if value:
                return value.lower()
        data = dict(item.get("data") or {})
        for key in ("label", "name", "series", "value"):
            value = str(data.get(key) or "").strip()
            if value:
                return value.lower()
        return ""

    def _control_value(self, item: Dict[str, Any]) -> str:
        value = str(item.get("value") or "").strip()
        if value:
            return value
        data = dict(item.get("data") or {})
        return str(data.get("value") or "").strip()

    def _control_drag_params(self, item: Dict[str, Any], instruction: str) -> Optional[Dict[str, Any]]:
        control_type = str(item.get("type") or item.get("role") or "").strip().lower()
        data = dict(item.get("data") or {})
        is_slider = control_type in {"slider", "range"} or data.get("role") == "slider" or data.get("control") == "slider"
        if control_type == "input":
            input_type = str(item.get("input_type") or data.get("input_type") or data.get("type") or "").lower()
            is_slider = input_type == "range" or is_slider
        if not is_slider:
            return None
        bbox = self._bbox(item)
        if not bbox:
            return None
        target_value = self._instruction_numeric_value(instruction)
        if target_value is None:
            return None
        min_value = self._numeric_control_field(item, "min")
        max_value = self._numeric_control_field(item, "max")
        current_value = self._numeric_control_field(item, "value")
        if min_value is None or max_value is None or max_value <= min_value:
            return None
        if current_value is None:
            current_value = min_value
        target_value = max(min_value, min(max_value, target_value))
        y = (bbox[1] + bbox[3]) / 2.0
        start_x = self._slider_x_for_value(bbox, min_value, max_value, current_value)
        end_x = self._slider_x_for_value(bbox, min_value, max_value, target_value)
        return {
            "start_point": [start_x, y],
            "end_point": [end_x, y],
            "current_value": current_value,
            "target_value": target_value,
            "min": min_value,
            "max": max_value,
        }

    def _numeric_control_field(self, item: Dict[str, Any], key: str) -> Optional[float]:
        data = dict(item.get("data") or {})
        value = item.get(key)
        if value in (None, ""):
            value = data.get(key)
        if value in (None, "") and key == "value":
            value = data.get("current") or data.get("current_value")
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _instruction_numeric_value(self, instruction: str) -> Optional[float]:
        matches = re.findall(r"[-+]?\d+(?:\.\d+)?", str(instruction or ""))
        if not matches:
            return None
        try:
            return float(matches[-1])
        except (TypeError, ValueError):
            return None

    def _slider_x_for_value(self, bbox: List[float], min_value: float, max_value: float, value: float) -> float:
        ratio = 0.0 if max_value <= min_value else (value - min_value) / (max_value - min_value)
        ratio = max(0.0, min(1.0, ratio))
        return bbox[0] + (bbox[2] - bbox[0]) * ratio

    def _mark_matches_series(self, mark: Dict[str, Any], series: str) -> bool:
        if not series:
            return True
        data = dict(mark.get("data") or {})
        value = data.get("series")
        return str(value or "").strip().lower() == series

    def _mark_matches_panel(self, mark: Dict[str, Any], panel: str) -> bool:
        if not panel:
            return True
        data = dict(mark.get("data") or {})
        value = self._normalize_panel(data.get("panel"))
        return value == panel

    def _normalize_panel(self, value: Any) -> str:
        text = str(value or "").strip().lower()
        if text.startswith("panel"):
            text = text[5:].strip("_- ")
        return text

    def _with_confidence(
        self,
        candidate: GroundingCandidate,
        confidence: float,
        evidence: Optional[Dict[str, Any]] = None,
    ) -> GroundingCandidate:
        candidate.confidence = max(float(candidate.confidence or 0.0), confidence)
        if evidence:
            candidate.evidence = {**dict(candidate.evidence or {}), **dict(evidence)}
        return candidate

    def _center(self, mark: Dict[str, Any]) -> Optional[List[float]]:
        center = mark.get("center")
        if isinstance(center, (list, tuple)) and len(center) == 2:
            try:
                return [float(center[0]), float(center[1])]
            except (TypeError, ValueError):
                return None
        bbox = self._bbox(mark)
        return self._bbox_center(bbox) if bbox else None

    def _bbox(self, item: Dict[str, Any]) -> Optional[List[float]]:
        bbox = item.get("bbox")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            try:
                return [float(value) for value in bbox]
            except (TypeError, ValueError):
                return None
        return None

    def _bar_height(self, mark: Dict[str, Any]) -> float:
        bbox = self._bbox(mark)
        if not bbox:
            return 0.0
        return abs(float(bbox[3]) - float(bbox[1]))

    def _numeric_value_or_screen_y(self, mark: Dict[str, Any], *, reverse: bool) -> float:
        data = dict(mark.get("data") or {})
        for key in ("value", "y", "amount"):
            value = data.get(key)
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        center = self._center(mark)
        if not center:
            return float("-inf") if reverse else float("inf")
        return -float(center[1])

    def _line_extrema_score(self, mark: Dict[str, Any], *, peak: bool) -> float:
        data = dict(mark.get("data") or {})
        for key in ("value", "y", "amount"):
            value = data.get(key)
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        point = self._line_extrema_point(mark, peak=peak)
        if point:
            return -float(point[1])
        center = self._center(mark)
        if not center:
            return float("-inf") if peak else float("inf")
        return -float(center[1])

    def _line_extrema_point(self, mark: Dict[str, Any], *, peak: bool) -> Optional[List[float]]:
        data = dict(mark.get("data") or {})
        key = "top_point" if peak else "bottom_point"
        point = data.get(key) or mark.get(key)
        if isinstance(point, (list, tuple)) and len(point) == 2:
            try:
                return [float(point[0]), float(point[1])]
            except (TypeError, ValueError):
                return None
        return None

    def _prefers_click(self, instruction_text: str) -> bool:
        click_terms = {"click", "select", "choose", "filter", "press"}
        hover_terms = {"hover", "tooltip", "tip"}
        tokens = set(str(instruction_text or "").lower().replace("_", " ").split())
        if tokens & hover_terms:
            return False
        return bool(tokens & click_terms)

    def _direction_from_text(self, text: str, *, default: str) -> str:
        tokens = self._label_tokens(text)
        for direction in ("left", "right", "up", "down"):
            if direction in tokens:
                return direction
        return default

    def _label_tokens(self, text: str) -> set[str]:
        return set(self._label_token_list(text))

    def _candidate_slug(self, text: str) -> str:
        tokens = [token for token in self._label_token_list(text) if token not in {"legend", "item"}]
        return "_".join(tokens[:4]) or "item"

    def _label_token_list(self, text: str) -> list[str]:
        cleaned = str(text or "").lower().replace("_", " ").replace("-", " ")
        return [token for token in cleaned.split() if token]

    def _union_mark_bbox(self, group: Sequence[tuple[Dict[str, Any], List[float]]]) -> List[float]:
        boxes: list[list[float]] = []
        for mark, point in group:
            bbox = self._bbox(mark)
            if bbox:
                boxes.append(bbox)
            else:
                boxes.append([point[0], point[1], point[0], point[1]])
        return [
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        ]

    def _bbox_center(self, bbox: Optional[List[float]]) -> Optional[List[float]]:
        if not bbox:
            return None
        return [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]

    def _pad_bbox(self, bbox: List[float], padding: float) -> List[float]:
        return [bbox[0] - padding, bbox[1] - padding, bbox[2] + padding, bbox[3] + padding]

    def _dedupe_candidates(self, candidates: Iterable[GroundingCandidate]) -> List[GroundingCandidate]:
        seen: set[tuple[Any, ...]] = set()
        result: list[GroundingCandidate] = []
        for candidate in candidates:
            bbox = candidate.bbox or []
            point = candidate.point or []
            key = (
                candidate.target_type,
                tuple(round(float(value), 2) for value in bbox),
                tuple(round(float(value), 2) for value in point),
                candidate.required_skill,
            )
            if key in seen:
                continue
            seen.add(key)
            result.append(candidate)
        result.sort(key=lambda item: item.confidence, reverse=True)
        return result

    def _rank_candidates(
        self,
        candidates: List[GroundingCandidate],
        *,
        plan: Dict[str, Any],
        task_intent: Dict[str, Any],
    ) -> List[GroundingCandidate]:
        if not candidates:
            return []
        if not plan:
            return candidates
        ranked = list(candidates)
        ranked.sort(
            key=lambda candidate: (
                self._candidate_plan_score(candidate, plan=plan, task_intent=task_intent),
                float(candidate.confidence or 0.0),
            ),
            reverse=True,
        )
        for index, candidate in enumerate(ranked):
            evidence = dict(candidate.evidence or {})
            evidence.setdefault("ranking", {})
            evidence["ranking"] = {
                **dict(evidence.get("ranking") or {}),
                "rank": index,
                "plan_score": self._candidate_plan_score(candidate, plan=plan, task_intent=task_intent),
                "ranker": "plan_first_rule_v1",
            }
            candidate.evidence = evidence
        return ranked

    def _candidate_plan_score(
        self,
        candidate: GroundingCandidate,
        *,
        plan: Dict[str, Any],
        task_intent: Dict[str, Any],
    ) -> float:
        score = 0.0
        primary_skill = str(plan.get("primary_skill") or "")
        if primary_skill and candidate.required_skill == primary_skill:
            score += 4.0
        target_semantics = dict(plan.get("target_semantics") or {})
        target_terms = set(target_semantics.get("target_terms") or [])
        target_terms |= set((task_intent.get("target_hints") or {}).get("target_terms") or [])
        description = f"{candidate.candidate_id} {candidate.target_type} {candidate.description}".lower()
        score += 0.5 * sum(1 for term in target_terms if str(term).lower() in description)
        colors = set(target_semantics.get("colors") or [])
        evidence_text = str(candidate.evidence or {}).lower()
        score += 0.5 * sum(1 for color in colors if str(color).lower() in evidence_text or str(color).lower() in description)
        if candidate.target_type and candidate.target_type in str(target_semantics.get("target_type") or ""):
            score += 1.0
        return score


def ground_chart_targets(
    task_intent: TaskIntent | Dict[str, Any],
    chart_state: ChartState | Dict[str, Any],
    *,
    plan: Optional[InteractionPlan | Dict[str, Any]] = None,
    max_candidates: int = 8,
) -> List[GroundingCandidate]:
    return GroundingTools().ground(task_intent, chart_state, plan=plan, max_candidates=max_candidates)


__all__ = ["GroundingTools", "ground_chart_targets"]
