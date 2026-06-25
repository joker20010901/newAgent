"""Chart adapter registry."""

from newAgent.src.interaction.chart_adapters.base import ChartAdapter
from newAgent.src.interaction.chart_adapters.canvas_adapter import CanvasChartAdapter
from newAgent.src.interaction.chart_adapters.d3_adapter import D3ChartAdapter
from newAgent.src.interaction.chart_adapters.detector import ChartAdapterDetector
from newAgent.src.interaction.chart_adapters.echarts_adapter import EChartsChartAdapter
from newAgent.src.interaction.chart_adapters.fallback_adapter import FallbackChartAdapter
from newAgent.src.interaction.chart_adapters.plotly_adapter import PlotlyChartAdapter
from newAgent.src.interaction.chart_adapters.svg_adapter import SvgChartAdapter

__all__ = [
    "CanvasChartAdapter",
    "ChartAdapter",
    "ChartAdapterDetector",
    "D3ChartAdapter",
    "EChartsChartAdapter",
    "FallbackChartAdapter",
    "PlotlyChartAdapter",
    "SvgChartAdapter",
]
