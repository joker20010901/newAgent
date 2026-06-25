"""D3 page probe utilities.

The probe reads live D3/SVG chart marks and page-exposed D3 interaction state
into the generic observation shape consumed by the chart adapters.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List


D3_PROBE_SCRIPT = r"""
() => {
  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }
  function bboxToObject(rect) {
    return { x: rect.left, y: rect.top, width: rect.width, height: rect.height };
  }
  function bboxToList(rect) {
    return [rect.left, rect.top, rect.right, rect.bottom];
  }
  function finiteNumber(value) {
    if (value == null || value === '') return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }
  function safeDatum(element) {
    const datum = element && element.__data__;
    if (datum == null) return {};
    if (typeof datum !== 'object') return { value: datum };
    const output = {};
    for (const key of Object.keys(datum)) {
      const value = datum[key];
      if (value == null || ['string', 'number', 'boolean'].includes(typeof value)) {
        output[key] = value;
      }
    }
    return output;
  }
  function textValue(element, datum) {
    return String(
      element.getAttribute('data-label')
      || element.getAttribute('aria-label')
      || element.getAttribute('title')
      || datum.label
      || datum.name
      || datum.x
      || ''
    );
  }
  function markValue(datum, element) {
    for (const key of ['value', 'y', 'amount']) {
      const value = datum[key] != null ? datum[key] : element.getAttribute(`data-${key}`);
      const number = finiteNumber(value);
      if (number != null) return number;
    }
    return null;
  }
  function styleValue(element, property, fallback) {
    const attr = element.getAttribute(property);
    if (attr) return attr;
    try {
      return getComputedStyle(element)[property] || fallback;
    } catch (error) {
      return fallback;
    }
  }
  function isVisible(element, rect) {
    if (!rect || rect.width <= 0 || rect.height <= 0) return false;
    const style = getComputedStyle(element);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    if (Number(style.opacity || 1) <= 0.02) return false;
    return true;
  }
  function roleOf(element, datum) {
    return String(
      element.getAttribute('data-role')
      || datum.role
      || ''
    ).toLowerCase();
  }
  function normalizeType(element) {
    const tag = String(element.tagName || '').toLowerCase();
    if (tag === 'circle' || tag === 'ellipse') return 'point';
    if (tag === 'rect') return 'bar';
    if (tag === 'path' || tag === 'polyline' || tag === 'line') return 'line';
    return tag || 'mark';
  }
  function markTypeForAdapter(markType) {
    if (markType === 'bar') return 'bar';
    if (markType === 'line') return 'line';
    return 'point';
  }
  function labelFor(datum, element, value) {
    const label = textValue(element, datum);
    if (label && value != null) return `${label} ${value}`;
    if (datum.x != null && value != null) return `${datum.x} ${value}`;
    return label || String(value == null ? '' : value);
  }
  function collectMarks(svg) {
    const selectors = [
      '[data-role="mark"]',
      '.mark',
      'circle',
      'rect[data-bar]',
      'path[data-role="mark"]',
      'polyline[data-role="mark"]'
    ];
    const elements = Array.from(svg.querySelectorAll(selectors.join(',')));
    const marks = [];
    const seen = new Set();
    for (let index = 0; index < elements.length; index += 1) {
      const element = elements[index];
      if (seen.has(element)) continue;
      seen.add(element);
      const datum = safeDatum(element);
      const role = roleOf(element, datum);
      if (['axis', 'legend', 'label', 'text', 'brush', 'overlay'].includes(role)) continue;
      const rect = element.getBoundingClientRect();
      if (!isVisible(element, rect)) continue;
      const rawType = normalizeType(element);
      const value = markValue(datum, element);
      const text = labelFor(datum, element, value);
      const bbox = bboxToList(rect);
      const selected = element.getAttribute('data-selected') || (element.classList.contains('selected') ? 'selected' : '');
      marks.push({
        id: element.id || element.getAttribute('data-id') || `${rawType}_${index}_${String(datum.x || datum.label || index).replace(/\s+/g, '_')}`,
        type: markTypeForAdapter(rawType),
        bbox,
        center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
        color: styleValue(element, 'fill', '') || styleValue(element, 'stroke', ''),
        stroke: styleValue(element, 'stroke', ''),
        opacity: getComputedStyle(element).opacity,
        selected,
        label: text,
        value,
        x: datum.x != null ? datum.x : element.getAttribute('data-x'),
        y: datum.y != null ? datum.y : element.getAttribute('data-y'),
        series: datum.series || element.getAttribute('data-series') || '',
        panel: datum.panel || element.getAttribute('data-panel') || '',
        source: 'd3_dom_bound_data'
      });
    }
    return marks;
  }
  function collectLegends(svg) {
    const elements = Array.from(svg.querySelectorAll('[data-role="legend"], .legend-item, .legend [data-series]'));
    return elements.map((element, index) => {
      const rect = element.getBoundingClientRect();
      const datum = safeDatum(element);
      const name = String(element.getAttribute('data-series') || datum.series || datum.name || element.textContent || `Series ${index + 1}`).trim();
      const bbox = bboxToList(rect);
      return {
        id: element.id || `legend_${name}`,
        type: 'legend',
        text: `legend ${name}`,
        name,
        bbox,
        center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
        selected: element.classList.contains('hidden') ? 'hidden' : 'visible',
        data: { role: 'legend', series: name, selected: !element.classList.contains('hidden') },
        source: 'd3_legend_dom'
      };
    }).filter(item => item.bbox[2] > item.bbox[0] && item.bbox[3] > item.bbox[1]);
  }
  function tooltipState(root) {
    const candidates = Array.from(document.querySelectorAll('[role="tooltip"], .tooltip, #tooltip, .chart-tooltip'))
      .map(element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        const text = (element.textContent || '').trim();
        return {
          text,
          visible: Boolean(text) && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0,
          bbox: bboxToObject(rect)
        };
      })
      .filter(item => item.visible && item.text);
    const stateTooltip = (window.__d3ChartState && window.__d3ChartState.tooltip) || {};
    const tooltip = candidates[candidates.length - 1] || stateTooltip || { text: '', visible: false, bbox: null };
    return { text: tooltip.text || '', visible: Boolean(tooltip.visible), bbox: tooltip.bbox || null };
  }
  function brushExtent(svg) {
    const selection = svg.querySelector('.brush .selection');
    if (selection) {
      const rect = selection.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) return bboxToList(rect);
    }
    const state = window.__d3ChartState || {};
    return state.brushExtent || state.brush_extent || null;
  }
  function controlState() {
    const state = window.__d3ChartState || {};
    const hiddenSeries = asArray(state.hiddenSeries || state.hidden_series);
    const control = state.controlState || state.control_state || {};
    return { hiddenSeries, ...control };
  }
  function axisDomains(marks) {
    const state = window.__d3ChartState || {};
    const axis = state.axisDomains || state.axis_domains;
    if (axis) return axis;
    const xValues = marks.map(mark => mark.x).filter(value => value != null && value !== '');
    const yValues = marks.map(mark => finiteNumber(mark.y)).filter(value => value != null);
    return {
      x: xValues.length ? Array.from(new Set(xValues.map(value => String(value)))) : null,
      y: yValues.length ? [Math.min(...yValues), Math.max(...yValues)] : null
    };
  }
  function chartType(marks) {
    const state = window.__d3ChartState || {};
    if (state.chartType || state.chart_type) return state.chartType || state.chart_type;
    const types = marks.reduce((acc, mark) => {
      acc[mark.type] = (acc[mark.type] || 0) + 1;
      return acc;
    }, {});
    if ((types.bar || 0) >= 2) return 'bar_chart';
    if ((types.line || 0) >= 1 || (types.point || 0) >= 2) return 'line_chart';
    return marks.length ? 'scatter_plot' : 'unknown';
  }
  function selectedCount() {
    const state = window.__d3ChartState || {};
    const value = state.selectedCount != null ? state.selectedCount : state.selected_count;
    const number = finiteNumber(value);
    return number == null ? null : number;
  }
  function hasD3Listener(root, eventNames) {
    const names = new Set(eventNames);
    const elements = [root, ...Array.from(root.querySelectorAll('*'))];
    return elements.some(element => {
      const listeners = Array.isArray(element.__on) ? element.__on : [];
      return listeners.some(item => names.has(String(item.type || '').toLowerCase()));
    });
  }
  function affordances(svg, marks) {
    const tooltipDomPresent = document.querySelectorAll('[role="tooltip"], .tooltip, #tooltip, .chart-tooltip').length > 0;
    const brushCount = svg.querySelectorAll('.brush').length;
    const zoomTargetCount = svg.querySelectorAll('[data-d3-zoom-target], .zoom, .zoom-rect').length;
    const tagCounts = marks.reduce((acc, mark) => {
      const type = String(mark.type || 'mark');
      acc[type] = (acc[type] || 0) + 1;
      return acc;
    }, {});
    const hoverListener = hasD3Listener(svg, ['mouseover', 'mousemove', 'mouseenter', 'pointermove', 'pointerover']);
    const clickListener = hasD3Listener(svg, ['click', 'pointerdown']);
    const zoomListener = hasD3Listener(svg, ['zoom', 'wheel', 'dblclick', 'mousedown', 'touchstart']);
    return {
      supports_hover_tooltip: Boolean(tooltipDomPresent || hoverListener),
      supports_brush: brushCount > 0,
      supports_zoom: zoomTargetCount > 0 || zoomListener,
      supports_click: clickListener,
      tooltip_dom_present: Boolean(tooltipDomPresent),
      hover_listener: Boolean(hoverListener),
      click_listener: Boolean(clickListener),
      zoom_listener: Boolean(zoomListener),
      brush_count: brushCount,
      zoom_target_count: zoomTargetCount,
      mark_count: marks.length,
      circle_count: tagCounts.point || 0,
      rect_count: tagCounts.bar || 0,
      path_count: tagCounts.line || 0
    };
  }
  const d3Present = typeof window.d3 !== 'undefined';
  const svgs = Array.from(document.querySelectorAll('svg[data-chart-library="d3"], svg[data-d3-chart], svg'));
  if (!d3Present && !svgs.length) {
    return { chart_library: 'd3', instances: [], error: 'd3_not_found' };
  }
  const instances = [];
  for (const svg of svgs) {
    const rect = svg.getBoundingClientRect();
    if (!rect || rect.width <= 0 || rect.height <= 0) continue;
    const marks = collectMarks(svg);
    const instanceAffordances = affordances(svg, marks);
    const axis = axisDomains(marks);
    const viewState = (window.__d3ChartState && window.__d3ChartState.viewState) || { axis_domain: axis };
    const control = controlState();
    const selected = selectedCount();
    instances.push({
      id: svg.id || String(instances.length),
      chart_type: chartType(marks),
      render_type: 'svg',
      bbox: bboxToObject(rect),
      axis_domains: axis,
      view_state: viewState,
      control_state: control,
      brush_extent: brushExtent(svg),
      selected_count: selected,
      tooltip: tooltipState(svg),
      legends: collectLegends(svg),
      candidate_points: marks,
      affordances: instanceAffordances,
      option_summary: {
        mark_count: marks.length,
        selected_count: selected,
        hidden_series: control.hiddenSeries || [],
        affordances: instanceAffordances
      }
    });
  }
  return {
    chart_library: 'd3',
    d3_version: d3Present ? String(window.d3.version || '') : '',
    viewport: {
      width: window.innerWidth,
      height: window.innerHeight,
      scrollX: window.scrollX,
      scrollY: window.scrollY
    },
    instances
  };
}
"""


class D3Probe:
    """Probe live D3/SVG charts into newAgent probe_data."""

    def probe(self, page: Any, task: str | None = None) -> Dict[str, Any]:
        payloads: list[dict[str, Any]] = []
        try:
            payloads.append(page.evaluate(D3_PROBE_SCRIPT))
        except Exception as exc:
            payloads.append({"chart_library": "d3", "instances": [], "error": str(exc)[:160]})

        for frame in getattr(page, "frames", []) or []:
            if frame == getattr(page, "main_frame", None):
                continue
            try:
                frame_payload = frame.evaluate(D3_PROBE_SCRIPT)
            except Exception:
                continue
            if not (frame_payload or {}).get("instances"):
                continue
            offset = self._frame_offset(frame)
            payloads.append(self._offset_payload(frame_payload, offset[0], offset[1]))

        for payload in payloads:
            if (payload or {}).get("instances"):
                return self.to_probe_data(payload, task=task)
        return self.to_probe_data(payloads[0] if payloads else {}, task=task)

    def to_probe_data(self, payload: Dict[str, Any], task: str | None = None) -> Dict[str, Any]:
        payload = dict(payload or {})
        instances = [dict(item) for item in payload.get("instances") or []]
        if not instances:
            return {
                "summary": {"chart_type": "unknown", "render_type": "svg", "affordances": self._empty_affordances()},
                "elements": [],
                "visualization": {"chart_bounds": None, "candidate_points": []},
                "metadata": {
                    "chart_library": "d3",
                    "d3_version": payload.get("d3_version", ""),
                    "error": payload.get("error", "d3_instance_not_found"),
                    "source": "D3Probe",
                },
            }
        selection = self._select_instance(instances, dict(payload.get("viewport") or {}), task=task)
        instance = selection["instance"]
        marks = self._marks(instance.get("candidate_points") or [])
        marks = self._filter_marks_to_chart_bbox(marks, instance.get("bbox"))
        legends = self._legends(instance.get("legends") or [])
        control_state = dict(instance.get("control_state") or {"hiddenSeries": []})
        axis_domains = dict(instance.get("axis_domains") or {})
        view_state = dict(instance.get("view_state") or {})
        if axis_domains and not view_state.get("axis_domain"):
            view_state["axis_domain"] = axis_domains
        tooltip = dict(instance.get("tooltip") or {})
        selected_count = instance.get("selected_count")
        brush_extent = instance.get("brush_extent")
        affordances = self._affordances(instance)
        return {
            "summary": {
                "chart_type": instance.get("chart_type") or "unknown",
                "render_type": "svg",
                "axis_domain": axis_domains or None,
                "control_state": control_state,
                "selected_count": selected_count,
                "brush_extent": brush_extent,
                "tooltip_visible": bool(tooltip.get("visible")),
                "tooltip_text": str(tooltip.get("text") or ""),
                "affordances": affordances,
            },
            "control_state": control_state,
            "view_state": view_state,
            "tooltip": tooltip,
            "brush_extent": brush_extent,
            "axes": self._axes(axis_domains),
            "legends": legends,
            "elements": [
                {
                    "type": "svg",
                    "tag": "svg",
                    "bbox": instance.get("bbox"),
                    "source": "D3Probe.svg",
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
                "chart_library": "d3",
                "d3_version": payload.get("d3_version", ""),
                "instances": len(instances),
                "selected_instance_id": instance.get("id", ""),
                "chart_instance_selection": {
                    "reason": selection.get("reason", ""),
                    "score": selection.get("score"),
                    "task": task or "",
                    "candidates": selection.get("candidates", []),
                },
                "viewport": dict(payload.get("viewport") or {}),
                "source": "D3Probe",
                "option_summary": {**dict(instance.get("option_summary") or {}), "affordances": affordances},
                "affordances": affordances,
            },
        }

    def _select_instance(self, instances: List[Dict[str, Any]], viewport: Dict[str, Any], *, task: str | None = None) -> Dict[str, Any]:
        if len(instances) == 1:
            return {
                "instance": instances[0],
                "reason": "single_instance",
                "score": None,
                "candidates": [self._instance_selection_summary(instances[0], viewport, task=task)],
            }
        width = self._float_or_default(viewport.get("width"), 0.0)
        height = self._float_or_default(viewport.get("height"), 0.0)

        summaries = [self._instance_selection_summary(instance, viewport, task=task) for instance in instances]

        def score(instance: Dict[str, Any]) -> tuple[float, float, float, float]:
            bbox = instance.get("bbox")
            area = self._bbox_area(bbox)
            mark_count = len(instance.get("candidate_points") or [])
            visible_area = self._visible_area(bbox, width, height)
            has_state = 1.0 if instance.get("brush_extent") is not None or instance.get("selected_count") is not None else 0.0
            task_score = self._task_affordance_score(instance, task, visible_area=visible_area)
            return (task_score, visible_area, float(mark_count) * 1000.0 + has_state, area)

        selected = max(instances, key=score)
        return {
            "instance": selected,
            "reason": "task_guided_score" if task else "visible_area_score",
            "score": list(score(selected)),
            "candidates": summaries,
        }

    def _task_affordance_score(self, instance: Dict[str, Any], task: str | None, *, visible_area: float) -> float:
        if not task or visible_area <= 1.0:
            return 0.0
        text = str(task or "").lower()
        affordances = self._affordances(instance)
        score = 0.0
        if any(term in text for term in ("brush", "lasso", "select region", "cluster", "range")):
            score += 100.0 if affordances.get("supports_brush") else 0.0
        if any(term in text for term in ("hover", "tooltip", "read", "value")):
            score += 40.0 if affordances.get("supports_hover_tooltip") else 0.0
        if any(term in text for term in ("zoom", "pan", "scroll")):
            score += 40.0 if affordances.get("supports_zoom") else 0.0
        if any(term in text for term in ("map", "country", "region", "choropleth")):
            score += float(affordances.get("path_count") or 0)
        return score

    def _instance_selection_summary(
        self,
        instance: Dict[str, Any],
        viewport: Dict[str, Any],
        *,
        task: str | None,
    ) -> Dict[str, Any]:
        width = self._float_or_default(viewport.get("width"), 0.0)
        height = self._float_or_default(viewport.get("height"), 0.0)
        visible_area = self._visible_area(instance.get("bbox"), width, height)
        return {
            "id": instance.get("id", ""),
            "chart_type": instance.get("chart_type", "unknown"),
            "visible_area": visible_area,
            "mark_count": len(instance.get("candidate_points") or []),
            "affordances": self._affordances(instance),
            "task_affordance_score": self._task_affordance_score(instance, task, visible_area=visible_area),
        }

    def _affordances(self, instance: Dict[str, Any]) -> Dict[str, Any]:
        payload = dict(instance.get("affordances") or {})
        option_summary = dict(instance.get("option_summary") or {})
        if not payload and isinstance(option_summary.get("affordances"), dict):
            payload = dict(option_summary.get("affordances") or {})
        merged = self._empty_affordances()
        merged.update(payload)
        merged["mark_count"] = int(merged.get("mark_count") or len(instance.get("candidate_points") or []))
        return merged

    def _empty_affordances(self) -> Dict[str, Any]:
        return {
            "supports_hover_tooltip": False,
            "supports_brush": False,
            "supports_zoom": False,
            "supports_click": False,
            "tooltip_dom_present": False,
            "hover_listener": False,
            "click_listener": False,
            "zoom_listener": False,
            "brush_count": 0,
            "zoom_target_count": 0,
            "mark_count": 0,
            "circle_count": 0,
            "rect_count": 0,
            "path_count": 0,
        }

    def _marks(self, raw_marks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        marks: list[dict[str, Any]] = []
        for index, item in enumerate(raw_marks):
            mark = dict(item or {})
            mark_type = str(mark.get("type") or "").lower()
            normalized_type = "rect" if mark_type == "bar" else ("path" if mark_type == "line" else "circle")
            data = {
                key: mark.get(key)
                for key in ("label", "value", "x", "y", "series", "panel")
                if key in mark and mark.get(key) not in (None, "")
            }
            if "label" not in data and mark.get("label"):
                data["label"] = mark.get("label")
            marks.append(
                {
                    "id": str(mark.get("id") or f"d3_mark_{index}"),
                    "type": normalized_type,
                    "bbox": mark.get("bbox"),
                    "center": mark.get("center"),
                    "fill": mark.get("color") or "#1f77b4",
                    "stroke": mark.get("stroke"),
                    "opacity": mark.get("opacity"),
                    "selected": mark.get("selected"),
                    "text": str(mark.get("label") or "")[:120],
                    "source": mark.get("source") or "d3_dom_bound_data",
                    "data": data,
                }
            )
        return marks

    def _filter_marks_to_chart_bbox(self, marks: List[Dict[str, Any]], bbox: Any) -> List[Dict[str, Any]]:
        if not isinstance(bbox, dict):
            return marks
        try:
            x1 = float(bbox.get("x") or 0)
            y1 = float(bbox.get("y") or 0)
            x2 = x1 + float(bbox.get("width") or 0)
            y2 = y1 + float(bbox.get("height") or 0)
        except (TypeError, ValueError):
            return marks
        if x2 <= x1 or y2 <= y1:
            return marks

        pad = 2.0
        filtered: list[dict[str, Any]] = []
        for mark in marks:
            mark_bbox = mark.get("bbox")
            if not isinstance(mark_bbox, (list, tuple)) or len(mark_bbox) < 4:
                filtered.append(mark)
                continue
            try:
                cx = (float(mark_bbox[0]) + float(mark_bbox[2])) / 2.0
                cy = (float(mark_bbox[1]) + float(mark_bbox[3])) / 2.0
            except (TypeError, ValueError):
                filtered.append(mark)
                continue
            if x1 - pad <= cx <= x2 + pad and y1 - pad <= cy <= y2 + pad:
                filtered.append(mark)
        return filtered

    def _bbox_area(self, bbox: Any) -> float:
        if not isinstance(bbox, dict):
            return 0.0
        width = self._float_or_default(bbox.get("width"), 0.0)
        height = self._float_or_default(bbox.get("height"), 0.0)
        return max(0.0, width) * max(0.0, height)

    def _visible_area(self, bbox: Any, viewport_width: float, viewport_height: float) -> float:
        if not isinstance(bbox, dict) or viewport_width <= 0 or viewport_height <= 0:
            return self._bbox_area(bbox)
        x1 = self._float_or_default(bbox.get("x"), 0.0)
        y1 = self._float_or_default(bbox.get("y"), 0.0)
        x2 = x1 + self._float_or_default(bbox.get("width"), 0.0)
        y2 = y1 + self._float_or_default(bbox.get("height"), 0.0)
        ix1 = max(0.0, x1)
        iy1 = max(0.0, y1)
        ix2 = min(viewport_width, x2)
        iy2 = min(viewport_height, y2)
        return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)

    def _float_or_default(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _legends(self, raw_legends: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        legends: list[dict[str, Any]] = []
        for index, item in enumerate(raw_legends):
            legend = dict(item or {})
            data = dict(legend.get("data") or {})
            legends.append(
                {
                    "id": str(legend.get("id") or f"d3_legend_{index}"),
                    "text": str(legend.get("text") or legend.get("name") or "")[:120],
                    "name": str(legend.get("name") or legend.get("text") or "")[:120],
                    "bbox": legend.get("bbox"),
                    "center": legend.get("center"),
                    "selected": legend.get("selected"),
                    "source": legend.get("source") or "d3_legend_dom",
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
            axes.append({"name": name, "domain": domain, "source": "D3Probe"})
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
            instance["brush_extent"] = self._offset_bbox(instance.get("brush_extent"), dx, dy)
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


__all__ = ["D3_PROBE_SCRIPT", "D3Probe"]
