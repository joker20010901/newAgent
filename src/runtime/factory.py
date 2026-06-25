"""Runtime backend factory helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from newAgent.src.runtime.backend import BrowserRuntimeBackend, RuntimeBackend
from newAgent.src.runtime.d3_backend import D3RuntimeBackend
from newAgent.src.runtime.image_backend import ImageRuntimeBackend
from newAgent.src.runtime.plotly_backend import PlotlyRuntimeBackend


class RuntimeBackendFactory:
    """Create runtime backends from explicit specs."""

    def create(self, spec: RuntimeBackend | Dict[str, Any] | Any) -> RuntimeBackend:
        if isinstance(spec, RuntimeBackend):
            return spec
        if not isinstance(spec, dict):
            return BrowserRuntimeBackend(spec)

        backend_type = str(spec.get("backend_type") or spec.get("type") or "").lower()
        if backend_type in {"browser", "web"}:
            browser = spec.get("browser")
            if browser is None:
                raise ValueError("Browser backend spec requires a browser object.")
            return BrowserRuntimeBackend(browser)
        if backend_type == "plotly":
            page = spec.get("page")
            if page is None:
                raise ValueError("Plotly backend spec requires a page object.")
            return PlotlyRuntimeBackend(
                page,
                screenshot_path=Path(spec.get("screenshot_path") or "logs/screenshots/plotly.png"),
            )
        if backend_type == "d3":
            page = spec.get("page")
            if page is None:
                raise ValueError("D3 backend spec requires a page object.")
            return D3RuntimeBackend(
                page,
                screenshot_path=Path(spec.get("screenshot_path") or "logs/screenshots/d3.png"),
            )
        if backend_type == "image":
            image_path = spec.get("image_path") or spec.get("path")
            if not image_path:
                raise ValueError("Image backend spec requires image_path.")
            return ImageRuntimeBackend(
                Path(image_path),
                metadata=dict(spec.get("metadata") or {}),
                viewport=dict(spec.get("viewport") or {}),
                use_vlm_analysis=bool(spec.get("use_vlm_analysis", False)),
            )
        raise ValueError(f"Unsupported runtime backend type: {backend_type or type(spec)}")


def create_runtime_backend(spec: RuntimeBackend | Dict[str, Any] | Any) -> RuntimeBackend:
    return RuntimeBackendFactory().create(spec)


__all__ = ["RuntimeBackendFactory", "create_runtime_backend"]
