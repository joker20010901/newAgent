"""Coarse visual scene understanding for chart interaction tasks."""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, Optional

from newAgent.src.interaction.models import ChartState, TaskIntent, VisualScene


VisualSceneCallable = Callable[[Dict[str, Any]], Any]


class VisualSceneInterpreter:
    """Interpret screenshot-level layout and interaction affordances.

    The default implementation is deterministic and lightweight. A real VLM can
    be plugged in with ``visual_fn`` while preserving the same structured output.
    """

    def __init__(self, visual_fn: Optional[VisualSceneCallable] = None) -> None:
        self.visual_fn = visual_fn

    def interpret(
        self,
        *,
        task_intent: TaskIntent,
        observation: Dict[str, Any],
        chart_state: ChartState,
        history: Optional[list[Dict[str, Any]]] = None,
        recovery_hints: Optional[Dict[str, Any]] = None,
    ) -> VisualScene:
        payload = {
            "task_intent": task_intent.to_dict(),
            "observation": dict(observation or {}),
            "chart_state": chart_state.to_dict(),
            "history": list(history or []),
            "recovery_hints": dict(recovery_hints or {}),
        }
        if self.visual_fn is not None:
            response = self.visual_fn(payload)
            return self._scene_from_response(response)
        return self._heuristic_scene(payload)

    def _scene_from_response(self, response: Any) -> VisualScene:
        if isinstance(response, VisualScene):
            return response
        payload = dict(response or {}) if isinstance(response, dict) else {"raw_response": response}
        return VisualScene(
            chart_genre=str(payload.get("chart_genre") or "unknown"),
            layout=dict(payload.get("layout") or {}),
            interaction_affordances=list(payload.get("interaction_affordances") or []),
            target_grounding_hints=list(payload.get("target_grounding_hints") or []),
            recommended_skills=list(payload.get("recommended_skills") or []),
            confidence=float(payload.get("confidence", 0.0) or 0.0),
            source=str(payload.get("source") or "vlm"),
            raw_response=payload.get("raw_response", response),
            metadata=dict(payload.get("metadata") or {}),
        )

    def _heuristic_scene(self, payload: Dict[str, Any]) -> VisualScene:
        intent = dict(payload.get("task_intent") or {})
        observation = dict(payload.get("observation") or {})
        chart_state = dict(payload.get("chart_state") or {})
        target_hints = dict(intent.get("target_hints") or {})
        instruction = str(intent.get("instruction") or observation.get("instruction") or observation.get("task") or "")
        time_interval = dict(target_hints.get("time_interval") or {})
        axis_domains = dict(chart_state.get("axis_domains") or {})
        x_domain = axis_domains.get("x") or []
        chart_bbox = chart_state.get("chart_bbox")
        chart_type = str(chart_state.get("chart_type") or "").lower()
        metadata = dict(chart_state.get("metadata") or {})
        option_summary = dict((metadata.get("probe_metadata") or {}).get("option_summary") or {})
        has_data_zoom = bool(option_summary.get("data_zoom"))
        looks_intraday = self._looks_intraday(instruction, x_domain)
        interaction_affordances: list[dict[str, Any]] = []
        target_grounding_hints: list[dict[str, Any]] = []
        recommended_skills: list[str] = []

        if has_data_zoom or time_interval:
            affordance = {
                "type": "range_slider" if has_data_zoom else "interval_region",
                "role": "time_interval_selector",
                "location": "bottom" if has_data_zoom else "chart_plot",
                "operation": "drag_interval",
                "confidence": 0.72 if has_data_zoom else 0.55,
                "evidence": {
                    "has_data_zoom": has_data_zoom,
                    "chart_bbox": chart_bbox,
                    "axis_domain_sample": list(x_domain[:8]) if isinstance(x_domain, list) else x_domain,
                },
            }
            interaction_affordances.append(affordance)
            if time_interval:
                recommended_skills.append("drag_control" if has_data_zoom else "vision_brush")

        if time_interval:
            target_grounding_hints.append(
                {
                    "hint_id": "visual_time_interval",
                    "target_type": "time_interval",
                    "required_skill": "drag_control" if has_data_zoom else "vision_brush",
                    "description": f"{time_interval.get('start_label')} to {time_interval.get('end_label')} interval",
                    "time_interval": time_interval,
                    "affordance": "range_slider" if has_data_zoom else "chart_plot_interval",
                    "location": "bottom" if has_data_zoom else "plot_area",
                    "confidence": 0.74 if looks_intraday else 0.62,
                    "visual_evidence": {
                        "x_axis_structure": "broken_trading_day" if looks_intraday else "time_or_category_axis",
                        "chart_type": chart_type,
                        "axis_domain_sample": list(x_domain[:10]) if isinstance(x_domain, list) else x_domain,
                    },
                }
            )

        genre = "stock_intraday_line_chart" if looks_intraday else ("line_chart" if "line" in chart_type else "unknown")
        return VisualScene(
            chart_genre=genre,
            layout={
                "main_plot": {"bbox": chart_bbox},
                "range_selector": self._range_selector_layout(chart_bbox, option_summary=option_summary) if has_data_zoom else {},
                "x_axis_structure": "broken_trading_day" if looks_intraday else "unknown",
            },
            interaction_affordances=interaction_affordances,
            target_grounding_hints=target_grounding_hints,
            recommended_skills=recommended_skills,
            confidence=0.68 if target_grounding_hints else 0.25,
            source="heuristic_visual_scene",
            metadata={"uses_screenshot_path": bool(observation.get("screenshot_path"))},
        )

    def _looks_intraday(self, instruction: str, x_domain: Any) -> bool:
        text = str(instruction or "").lower()
        if any(term in text for term in ("intraday", "stock", "\u80a1\u7968", "\u80a1\u5e02", "\u5206\u65f6", "\u4ea4\u6613")):
            return True
        values = [str(item) for item in x_domain[:20]] if isinstance(x_domain, list) else []
        joined = " ".join(values)
        return bool(re.search(r"9:30|09:30|11:30|13:30|15:00|15:30", joined))

    def _range_selector_layout(self, chart_bbox: Any, *, option_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        zoom_layout = dict((option_summary or {}).get("data_zoom_layout") or {})
        track_bbox = zoom_layout.get("track_bbox")
        if isinstance(track_bbox, (list, tuple)) and len(track_bbox) == 4:
            return {
                "location": "bottom",
                "bbox": [float(value) for value in track_bbox],
                "source": "echarts_data_zoom_layout",
            }
        if not isinstance(chart_bbox, (list, tuple)) or len(chart_bbox) != 4:
            return {"location": "bottom"}
        x1, y1, x2, y2 = [float(value) for value in chart_bbox]
        height = max(12.0, (y2 - y1) * 0.12)
        return {
            "location": "bottom",
            "bbox": [x1, max(y1, y2 - height), x2, y2],
        }


__all__ = ["VisualSceneCallable", "VisualSceneInterpreter"]
