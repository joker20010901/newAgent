"""Plotly page probe utilities.

The probe reads live Plotly graph divs and emits the generic observation shape
consumed by the adapter-driven chart parser.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List


PLOTLY_PROBE_SCRIPT = r"""
() => {
  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }
  function bboxToObject(rect) {
    return { x: rect.left, y: rect.top, width: rect.width, height: rect.height };
  }
  function finiteNumber(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }
  function axisKey(ref, fallback) {
    const value = String(ref || fallback || '').toLowerCase();
    if (value === 'x') return 'xaxis';
    if (value === 'y') return 'yaxis';
    const match = value.match(/^([xy])(\d+)$/);
    if (!match) return fallback || 'xaxis';
    return `${match[1]}axis${match[2]}`;
  }
  function axisType(axis) {
    return String((axis && axis.type) || 'linear').toLowerCase();
  }
  function categoryValues(axis, traceValues) {
    const categories = asArray(axis && axis._categories).map(item => String(item));
    if (categories.length) return categories;
    const seen = new Set();
    const values = [];
    for (const value of traceValues) {
      const label = String(value);
      if (seen.has(label)) continue;
      seen.add(label);
      values.push(label);
    }
    return values;
  }
  function categoryIndex(axis, value, fallbackIndex) {
    const categories = categoryValues(axis, []);
    const label = String(value);
    const index = categories.findIndex(item => String(item) === label);
    return index >= 0 ? index : fallbackIndex;
  }
  function coordinateForAxis(axis, value, fallbackIndex) {
    if (axisType(axis) === 'category') {
      return categoryIndex(axis, value, fallbackIndex);
    }
    const numeric = finiteNumber(value);
    return numeric == null ? fallbackIndex : numeric;
  }
  function axisPixel(axis, coord) {
    if (!axis || typeof axis.c2p !== 'function') return null;
    try {
      const pixel = Number(axis.c2p(coord));
      return Number.isFinite(pixel) ? pixel : null;
    } catch (error) {
      return null;
    }
  }
  function screenPoint(rect, size, xAxis, yAxis, xCoord, yCoord) {
    const x = axisPixel(xAxis, xCoord);
    const y = axisPixel(yAxis, yCoord);
    if (x == null || y == null) return null;
    return [
      Number(rect.left) + Number(size.l || 0) + x,
      Number(rect.top) + Number(size.t || 0) + y
    ];
  }
  function axisContains(axis, coord) {
    const range = asArray(axis && axis.range);
    if (range.length < 2) return true;
    const start = Number(range[0]);
    const end = Number(range[1]);
    if (!Number.isFinite(start) || !Number.isFinite(end)) return true;
    const lower = Math.min(start, end);
    const upper = Math.max(start, end);
    return Number(coord) >= lower - 1e-6 && Number(coord) <= upper + 1e-6;
  }
  function axisDomain(axis, traceValues) {
    const range = asArray(axis && axis.range);
    if (axisType(axis) === 'category') {
      const categories = categoryValues(axis, traceValues);
      if (!categories.length) return null;
      if (range.length >= 2 && Number.isFinite(Number(range[0])) && Number.isFinite(Number(range[1]))) {
        const lower = Math.min(Number(range[0]), Number(range[1]));
        const upper = Math.max(Number(range[0]), Number(range[1]));
        const start = Math.max(0, Math.ceil(lower));
        const end = Math.min(categories.length - 1, Math.floor(upper));
        return categories.slice(start, end + 1);
      }
      return categories;
    }
    if (range.length >= 2) return [range[0], range[1]];
    const values = traceValues.map(finiteNumber).filter(value => value != null);
    if (!values.length) return null;
    return [Math.min(...values), Math.max(...values)];
  }
  function traceVisible(trace, fullTrace) {
    const visible = (fullTrace && fullTrace.visible != null) ? fullTrace.visible : trace.visible;
    return visible !== false && visible !== 'legendonly';
  }
  function traceName(trace, fullTrace, index) {
    return String((fullTrace && fullTrace.name) || trace.name || `Series ${index + 1}`);
  }
  function chartType(fullData) {
    const visible = asArray(fullData).find(trace => trace.visible !== false && trace.visible !== 'legendonly') || asArray(fullData)[0] || {};
    const type = String(visible.type || '').toLowerCase();
    const mode = String(visible.mode || '').toLowerCase();
    if (type === 'bar') return 'bar_chart';
    if (type === 'scatter' && mode.includes('lines')) return 'line_chart';
    if (type === 'scatter') return 'scatter_plot';
    return type ? `${type}_chart` : 'unknown';
  }
  function markerColor(trace, fullTrace, index) {
    const marker = (fullTrace && fullTrace.marker) || trace.marker || {};
    const line = (fullTrace && fullTrace.line) || trace.line || {};
    const value = marker.color || line.color || '#1f77b4';
    if (Array.isArray(value)) return value[index] || value[0] || '#1f77b4';
    return value;
  }
  function markerSize(trace, fullTrace, index) {
    const marker = (fullTrace && fullTrace.marker) || trace.marker || {};
    const value = marker.size || 8;
    const size = Array.isArray(value) ? Number(value[index] || value[0] || 8) : Number(value);
    return Number.isFinite(size) ? Math.max(6, size) : 8;
  }
  function yValue(trace, dataIndex) {
    const values = asArray(trace.y);
    const value = values.length ? values[dataIndex] : dataIndex;
    return finiteNumber(value);
  }
  function xValue(trace, dataIndex) {
    const values = asArray(trace.x);
    return values.length ? values[dataIndex] : dataIndex;
  }
  function barBbox(point, yAxis, yCoord, xAxis, traceLength) {
    const basePixel = axisPixel(yAxis, 0);
    const plotBase = basePixel == null ? Number(yAxis._length || 0) : basePixel;
    const baseY = point[1] - axisPixel(yAxis, yCoord) + plotBase;
    const width = Math.max(8, Math.min(32, Number(xAxis._length || 240) / Math.max(10, traceLength * 2)));
    return [point[0] - width, Math.min(point[1], baseY), point[0] + width, Math.max(point[1], baseY)];
  }
  function collectTraceValues(data, fullData, axisName) {
    const values = [];
    for (let traceIndex = 0; traceIndex < asArray(data).length; traceIndex += 1) {
      const trace = data[traceIndex] || {};
      const fullTrace = asArray(fullData)[traceIndex] || {};
      if (!traceVisible(trace, fullTrace)) continue;
      const raw = axisName === 'x' ? asArray(trace.x) : asArray(trace.y);
      values.push(...raw);
    }
    return values;
  }
  function candidateMarks(gd, rect, size) {
    const data = asArray(gd.data);
    const fullData = asArray(gd._fullData);
    const layout = gd._fullLayout || {};
    const marks = [];
    for (let traceIndex = 0; traceIndex < data.length; traceIndex += 1) {
      const trace = data[traceIndex] || {};
      const fullTrace = fullData[traceIndex] || {};
      if (!traceVisible(trace, fullTrace)) continue;
      const type = String(fullTrace.type || trace.type || 'scatter').toLowerCase();
      if (!['scatter', 'bar'].includes(type)) continue;
      const xAxis = layout[axisKey(fullTrace.xaxis || trace.xaxis, 'xaxis')] || layout.xaxis || {};
      const yAxis = layout[axisKey(fullTrace.yaxis || trace.yaxis, 'yaxis')] || layout.yaxis || {};
      const xValues = asArray(trace.x);
      const yValues = asArray(trace.y);
      const length = Math.max(xValues.length, yValues.length);
      const series = traceName(trace, fullTrace, traceIndex);
      for (let dataIndex = 0; dataIndex < length; dataIndex += 1) {
        const rawX = xValue(trace, dataIndex);
        const y = yValue(trace, dataIndex);
        if (y == null) continue;
        const xCoord = coordinateForAxis(xAxis, rawX, dataIndex);
        const yCoord = y;
        if (!axisContains(xAxis, xCoord) || !axisContains(yAxis, yCoord)) continue;
        const point = screenPoint(rect, size, xAxis, yAxis, xCoord, yCoord);
        if (!point) continue;
        const label = `${rawX} ${y}`;
        const markSize = markerSize(trace, fullTrace, dataIndex);
        let bbox = [
          point[0] - markSize / 2,
          point[1] - markSize / 2,
          point[0] + markSize / 2,
          point[1] + markSize / 2
        ];
        let center = point;
        let markType = 'point';
        if (type === 'bar') {
          markType = 'bar';
          bbox = barBbox(point, yAxis, yCoord, xAxis, length);
          center = [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2];
        }
        marks.push({
          id: `${markType}_${traceIndex}_${String(rawX).replace(/\s+/g, '_')}`,
          type: markType,
          bbox,
          center,
          color: markerColor(trace, fullTrace, dataIndex),
          label,
          value: y,
          x: rawX,
          y,
          series,
          traceIndex,
          dataIndex,
          source: 'plotly_fullLayout_axis'
        });
      }
    }
    return marks;
  }
  function legendItems(gd, hiddenSeries) {
    const hidden = new Set(hiddenSeries || []);
    return Array.from(gd.querySelectorAll('.legend .traces')).map((element, index) => {
      const rect = element.getBoundingClientRect();
      const label = (element.textContent || '').trim() || `Series ${index + 1}`;
      const bbox = [rect.left, rect.top, rect.right, rect.bottom];
      return {
        id: `legend_${label}`,
        type: 'legend',
        text: `legend ${label}`,
        name: label,
        bbox,
        center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
        selected: hidden.has(label) ? 'hidden' : 'visible',
        data: {
          role: 'legend',
          series: label,
          selected: !hidden.has(label)
        },
        source: 'plotly_legend_dom'
      };
    });
  }
  function controlState(gd) {
    const hiddenSeries = [];
    const data = asArray(gd.data);
    const fullData = asArray(gd._fullData);
    for (let index = 0; index < data.length; index += 1) {
      const trace = data[index] || {};
      const fullTrace = fullData[index] || {};
      const visible = (fullTrace.visible != null) ? fullTrace.visible : trace.visible;
      if (visible === false || visible === 'legendonly') {
        hiddenSeries.push(traceName(trace, fullTrace, index));
      }
    }
    return { hiddenSeries };
  }
  function tooltipState(gd) {
    const hoverTexts = Array.from(gd.querySelectorAll('.hoverlayer .hovertext'))
      .map(element => {
        const rect = element.getBoundingClientRect();
        return {
          text: (element.textContent || '').trim(),
          visible: rect.width > 0 && rect.height > 0,
          bbox: bboxToObject(rect)
        };
      })
      .filter(item => item.visible && item.text);
    const tooltip = hoverTexts[hoverTexts.length - 1] || { text: '', visible: false, bbox: null };
    return { text: tooltip.text || '', visible: Boolean(tooltip.visible), bbox: tooltip.bbox };
  }
  const plotlyObj = window.Plotly;
  const graphDivs = Array.from(document.querySelectorAll('.js-plotly-plot'));
  if (!plotlyObj && !graphDivs.length) {
    return { chart_library: 'plotly', instances: [], error: 'plotly_not_found' };
  }
  const instances = [];
  for (const gd of graphDivs) {
    const layout = gd._fullLayout || {};
    const data = asArray(gd.data);
    const fullData = asArray(gd._fullData);
    const rect = gd.getBoundingClientRect();
    const size = layout._size || { l: 0, t: 0, w: rect.width, h: rect.height };
    const xAxis = layout.xaxis || {};
    const yAxis = layout.yaxis || {};
    const axisDomains = {
      x: axisDomain(xAxis, collectTraceValues(data, fullData, 'x')),
      y: axisDomain(yAxis, collectTraceValues(data, fullData, 'y'))
    };
    const control = controlState(gd);
    const marks = candidateMarks(gd, rect, size);
    instances.push({
      id: gd.id || String(instances.length),
      chart_type: chartType(fullData),
      render_type: 'svg',
      bbox: bboxToObject(rect),
      axis_domains: axisDomains,
      view_state: { axis_domain: axisDomains },
      control_state: control,
      tooltip: tooltipState(gd),
      legends: legendItems(gd, control.hiddenSeries),
      candidate_points: marks,
      option_summary: {
        series_count: data.length,
        mark_count: marks.length,
        hidden_series: control.hiddenSeries,
        xaxis_range: xAxis.range || null,
        yaxis_range: yAxis.range || null
      }
    });
  }
  return {
    chart_library: 'plotly',
    plotly_version: (plotlyObj && plotlyObj.version) || '',
    instances
  };
}
"""


class PlotlyProbe:
    """Probe live Plotly graph divs into newAgent probe_data."""

    def probe(self, page: Any) -> Dict[str, Any]:
        payloads: list[dict[str, Any]] = []
        try:
            payloads.append(page.evaluate(PLOTLY_PROBE_SCRIPT))
        except Exception as exc:
            payloads.append({"chart_library": "plotly", "instances": [], "error": str(exc)[:160]})

        for frame in getattr(page, "frames", []) or []:
            if frame == getattr(page, "main_frame", None):
                continue
            try:
                frame_payload = frame.evaluate(PLOTLY_PROBE_SCRIPT)
            except Exception:
                continue
            if not (frame_payload or {}).get("instances"):
                continue
            offset = self._frame_offset(frame)
            payloads.append(self._offset_payload(frame_payload, offset[0], offset[1]))

        for payload in payloads:
            if (payload or {}).get("instances"):
                return self.to_probe_data(payload)
        return self.to_probe_data(payloads[0] if payloads else {})

    def to_probe_data(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(payload or {})
        instances = [dict(item) for item in payload.get("instances") or []]
        if not instances:
            return {
                "summary": {"chart_type": "unknown", "render_type": "svg"},
                "elements": [],
                "visualization": {"chart_bounds": None, "candidate_points": []},
                "metadata": {
                    "chart_library": "plotly",
                    "plotly_version": payload.get("plotly_version", ""),
                    "error": payload.get("error", "plotly_instance_not_found"),
                    "source": "PlotlyProbe",
                },
            }
        instance = instances[0]
        marks = self._marks(instance.get("candidate_points") or [])
        legends = self._legends(instance.get("legends") or [])
        control_state = dict(instance.get("control_state") or {"hiddenSeries": []})
        axis_domains = dict(instance.get("axis_domains") or {})
        view_state = dict(instance.get("view_state") or {})
        if axis_domains and not view_state.get("axis_domain"):
            view_state["axis_domain"] = axis_domains
        tooltip = dict(instance.get("tooltip") or {})
        return {
            "summary": {
                "chart_type": instance.get("chart_type") or "unknown",
                "render_type": "svg",
                "axis_domain": axis_domains or None,
                "control_state": control_state,
                "tooltip_visible": bool(tooltip.get("visible")),
                "tooltip_text": str(tooltip.get("text") or ""),
            },
            "control_state": control_state,
            "view_state": view_state,
            "tooltip": tooltip,
            "axes": self._axes(axis_domains),
            "legends": legends,
            "elements": [
                {
                    "type": "svg",
                    "bbox": instance.get("bbox"),
                    "source": "PlotlyProbe.svg",
                }
            ],
            "visualization": {
                "chart_bounds": instance.get("bbox"),
                "candidate_points": marks,
                "element_count": {
                    "svg": 1,
                    "marks": len(marks),
                },
            },
            "metadata": {
                "chart_library": "plotly",
                "plotly_version": payload.get("plotly_version", ""),
                "instances": len(instances),
                "source": "PlotlyProbe",
                "option_summary": instance.get("option_summary") or {},
            },
        }

    def _marks(self, raw_marks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        marks: list[dict[str, Any]] = []
        for index, item in enumerate(raw_marks):
            mark = dict(item or {})
            mark_type = str(mark.get("type") or "").lower()
            normalized_type = "rect" if mark_type == "bar" else "circle"
            data = {
                key: mark.get(key)
                for key in ("label", "value", "x", "y", "series", "traceIndex", "dataIndex")
                if key in mark
            }
            marks.append(
                {
                    "id": str(mark.get("id") or f"plotly_mark_{index}"),
                    "type": normalized_type,
                    "bbox": mark.get("bbox"),
                    "center": mark.get("center"),
                    "fill": mark.get("color") or "#1f77b4",
                    "stroke": None,
                    "opacity": mark.get("opacity"),
                    "selected": mark.get("selected"),
                    "text": str(mark.get("label") or "")[:120],
                    "source": mark.get("source") or "plotly_fullLayout_axis",
                    "data": data,
                }
            )
        return marks

    def _legends(self, raw_legends: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        legends: list[dict[str, Any]] = []
        for index, item in enumerate(raw_legends):
            legend = dict(item or {})
            data = dict(legend.get("data") or {})
            legends.append(
                {
                    "id": str(legend.get("id") or f"plotly_legend_{index}"),
                    "text": str(legend.get("text") or legend.get("name") or "")[:120],
                    "name": str(legend.get("name") or legend.get("text") or "")[:120],
                    "bbox": legend.get("bbox"),
                    "center": legend.get("center"),
                    "selected": legend.get("selected"),
                    "source": legend.get("source") or "plotly_legend_dom",
                    "data": data,
                }
            )
        return legends

    def _axes(self, axis_domains: Dict[str, Any]) -> List[Dict[str, Any]]:
        axes: list[dict[str, Any]] = []
        for name in ("x", "y"):
            domain = axis_domains.get(name)
            if domain is None:
                continue
            axes.append({"name": name, "domain": domain, "source": "PlotlyProbe"})
        return axes

    def _frame_offset(self, frame: Any) -> tuple[float, float]:
        try:
            element = frame.frame_element()
            bbox = element.bounding_box()
        except Exception:
            bbox = None
        if not isinstance(bbox, dict):
            return (0.0, 0.0)
        return (float(bbox.get("x") or 0), float(bbox.get("y") or 0))

    def _offset_payload(self, payload: Dict[str, Any], dx: float, dy: float) -> Dict[str, Any]:
        adjusted = deepcopy(dict(payload or {}))
        for instance in adjusted.get("instances") or []:
            if not isinstance(instance, dict):
                continue
            bbox = instance.get("bbox")
            if isinstance(bbox, dict):
                bbox["x"] = float(bbox.get("x") or 0) + dx
                bbox["y"] = float(bbox.get("y") or 0) + dy
            tooltip = instance.get("tooltip")
            if isinstance(tooltip, dict) and isinstance(tooltip.get("bbox"), dict):
                tooltip["bbox"]["x"] = float(tooltip["bbox"].get("x") or 0) + dx
                tooltip["bbox"]["y"] = float(tooltip["bbox"].get("y") or 0) + dy
            for mark in instance.get("candidate_points") or []:
                if not isinstance(mark, dict):
                    continue
                mark["bbox"] = self._offset_bbox(mark.get("bbox"), dx, dy)
                mark["center"] = self._offset_point(mark.get("center"), dx, dy)
            for legend in instance.get("legends") or []:
                if not isinstance(legend, dict):
                    continue
                legend["bbox"] = self._offset_bbox(legend.get("bbox"), dx, dy)
                legend["center"] = self._offset_point(legend.get("center"), dx, dy)
        return adjusted

    def _offset_bbox(self, bbox: Any, dx: float, dy: float) -> Any:
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            return bbox
        return [float(bbox[0]) + dx, float(bbox[1]) + dy, float(bbox[2]) + dx, float(bbox[3]) + dy]

    def _offset_point(self, point: Any, dx: float, dy: float) -> Any:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            return point
        return [float(point[0]) + dx, float(point[1]) + dy]


__all__ = ["PLOTLY_PROBE_SCRIPT", "PlotlyProbe"]
