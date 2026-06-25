"""D3 chart adapter."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.interaction.chart_adapters.canvas_adapter import CanvasChartAdapter
from newAgent.src.interaction.models import ChartState


class D3ChartAdapter(CanvasChartAdapter):
    """Parse live D3 probes into normalized SVG chart state."""

    adapter_name = "d3"

    def supports(self, payload: Dict[str, Any]) -> bool:
        probe_data = dict(payload.get("probe_data") or {})
        metadata = dict(probe_data.get("metadata") or {})
        library = str(metadata.get("chart_library") or "").strip().lower()
        source = str(metadata.get("source") or "").strip().lower()
        return library == "d3" or source == "d3probe" or bool(metadata.get("d3_version"))

    def parse(self, payload: Dict[str, Any]) -> ChartState:
        chart_state = super().parse(payload)
        probe_data = dict(payload.get("probe_data") or {})
        summary = dict(probe_data.get("summary") or {})
        metadata = dict(probe_data.get("metadata") or {})
        visualization = dict(probe_data.get("visualization") or {})
        candidate_count = len(visualization.get("candidate_points") or [])
        axes = [dict(item) for item in probe_data.get("axes") or [] if isinstance(item, dict)]
        if axes:
            chart_state.axes = axes
        legends = [dict(item) for item in probe_data.get("legends") or [] if isinstance(item, dict)]
        if legends:
            chart_state.legends = legends
        chart_state.render_type = "svg"
        chart_state.metadata.update(
            {
                "source": "D3ChartAdapter",
                "adapter": self.adapter_name,
                "chart_library": "d3",
                "d3_version": metadata.get("d3_version", ""),
                "probe_metadata": metadata,
                "affordances": dict(summary.get("affordances") or metadata.get("affordances") or {}),
                "selected_instance_id": metadata.get("selected_instance_id", ""),
                "chart_instance_selection": dict(metadata.get("chart_instance_selection") or {}),
                "library_state_source": "d3_dom_bound_data",
                "requires_visual_grounding": candidate_count == 0,
                "library_mark_count": candidate_count,
            }
        )
        chart_state.interactions.insert(
            0,
            {
                "type": "library_probe",
                "library": "d3",
                "source": "D3ChartAdapter",
                "mark_count": candidate_count,
                "affordances": dict(summary.get("affordances") or metadata.get("affordances") or {}),
            },
        )
        return chart_state


__all__ = ["D3ChartAdapter"]
