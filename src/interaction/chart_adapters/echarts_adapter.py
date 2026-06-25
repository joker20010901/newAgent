"""ECharts chart adapter."""

from __future__ import annotations

from typing import Any, Dict

from newAgent.src.interaction.chart_adapters.canvas_adapter import CanvasChartAdapter
from newAgent.src.interaction.models import ChartState


class EChartsChartAdapter(CanvasChartAdapter):
    """Parse live ECharts probes into normalized canvas chart state."""

    adapter_name = "echarts"

    def supports(self, payload: Dict[str, Any]) -> bool:
        probe_data = dict(payload.get("probe_data") or {})
        metadata = dict(probe_data.get("metadata") or {})
        library = str(metadata.get("chart_library") or "").strip().lower()
        source = str(metadata.get("source") or "").strip().lower()
        return library == "echarts" or source == "echartsprobe" or bool(metadata.get("echarts_version"))

    def parse(self, payload: Dict[str, Any]) -> ChartState:
        chart_state = super().parse(payload)
        probe_data = dict(payload.get("probe_data") or {})
        metadata = dict(probe_data.get("metadata") or {})
        visualization = dict(probe_data.get("visualization") or {})
        candidate_count = len(visualization.get("candidate_points") or [])
        axes = [dict(item) for item in probe_data.get("axes") or [] if isinstance(item, dict)]
        if axes:
            chart_state.axes = axes
        legends = [dict(item) for item in probe_data.get("legends") or [] if isinstance(item, dict)]
        if legends:
            chart_state.legends = legends
        chart_state.metadata.update(
            {
                "source": "EChartsChartAdapter",
                "adapter": self.adapter_name,
                "chart_library": "echarts",
                "echarts_version": metadata.get("echarts_version", ""),
                "probe_metadata": metadata,
                "library_state_source": "echarts_convertToPixel",
                "requires_visual_grounding": candidate_count == 0,
                "library_mark_count": candidate_count,
            }
        )
        chart_state.interactions.insert(
            0,
            {
                "type": "library_probe",
                "library": "echarts",
                "source": "EChartsChartAdapter",
                "mark_count": candidate_count,
            },
        )
        return chart_state


__all__ = ["EChartsChartAdapter"]
