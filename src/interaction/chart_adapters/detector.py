"""Chart adapter selection."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from newAgent.src.interaction.chart_adapters.base import ChartAdapter
from newAgent.src.interaction.chart_adapters.canvas_adapter import CanvasChartAdapter
from newAgent.src.interaction.chart_adapters.d3_adapter import D3ChartAdapter
from newAgent.src.interaction.chart_adapters.echarts_adapter import EChartsChartAdapter
from newAgent.src.interaction.chart_adapters.fallback_adapter import FallbackChartAdapter
from newAgent.src.interaction.chart_adapters.plotly_adapter import PlotlyChartAdapter
from newAgent.src.interaction.chart_adapters.svg_adapter import SvgChartAdapter


class ChartAdapterDetector:
    """Choose the best adapter for an observation payload."""

    def __init__(self, adapters: Optional[Iterable[ChartAdapter]] = None) -> None:
        self.adapters: List[ChartAdapter] = list(
            adapters
            or [
                EChartsChartAdapter(),
                PlotlyChartAdapter(),
                D3ChartAdapter(),
                SvgChartAdapter(),
                CanvasChartAdapter(),
                FallbackChartAdapter(),
            ]
        )

    def select(self, payload: Dict[str, Any]) -> ChartAdapter:
        for adapter in self.adapters:
            if adapter.supports(payload):
                return adapter
        return FallbackChartAdapter()


__all__ = ["ChartAdapterDetector"]
