"""Runtime backend abstractions for chart/visual interaction environments."""

from newAgent.src.runtime.backend import (
    BackendCapabilities,
    BrowserRuntimeBackend,
    RuntimeBackend,
    apply_backend_capabilities,
    backend_from_browser,
)
from newAgent.src.runtime.d3_backend import D3RuntimeBackend
from newAgent.src.runtime.d3_probe import D3Probe
from newAgent.src.runtime.echarts_backend import EChartsRuntimeBackend
from newAgent.src.runtime.echarts_probe import EChartsProbe
from newAgent.src.runtime.factory import RuntimeBackendFactory, create_runtime_backend
from newAgent.src.runtime.image_backend import ImageRuntimeBackend
from newAgent.src.runtime.plotly_backend import PlotlyRuntimeBackend
from newAgent.src.runtime.plotly_probe import PlotlyProbe

__all__ = [
    "BackendCapabilities",
    "BrowserRuntimeBackend",
    "D3Probe",
    "D3RuntimeBackend",
    "EChartsProbe",
    "EChartsRuntimeBackend",
    "ImageRuntimeBackend",
    "PlotlyProbe",
    "PlotlyRuntimeBackend",
    "RuntimeBackend",
    "RuntimeBackendFactory",
    "apply_backend_capabilities",
    "backend_from_browser",
    "create_runtime_backend",
]
