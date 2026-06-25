"""ECharts page probe utilities.

The probe reads ECharts instances from a live page and emits the generic
canvas observation shape consumed by CanvasChartAdapter.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List


ECHARTS_PROBE_SCRIPT = r"""
() => {
  function bboxToObject(rect) {
    return { x: rect.left, y: rect.top, width: rect.width, height: rect.height };
  }
  function asArray(value) {
    return Array.isArray(value) ? value : [];
  }
  function seriesDataValue(item) {
    if (item && typeof item === 'object' && 'value' in item) return item.value;
    return item;
  }
  function pointValue(value, index) {
    if (Array.isArray(value)) return value;
    return [index, value];
  }
  function axisType(axis, fallback) {
    return String((axis && axis.type) || fallback || '').toLowerCase();
  }
  function chartType(series) {
    const type = String((series && series.type) || '').toLowerCase();
    if (type === 'bar') return 'bar_chart';
    if (type === 'line') return 'line_chart';
    if (type === 'scatter') return 'scatter_plot';
    return type ? `${type}_chart` : 'unknown';
  }
  function markType(series) {
    const type = String((series && series.type) || '').toLowerCase();
    if (type === 'bar') return 'bar';
    if (type === 'candlestick') return 'candlestick';
    if (type === 'line' || type === 'scatter') return 'point';
    return type || 'point';
  }
  function numericY(value) {
    if (Array.isArray(value)) return Number(value[value.length - 1]);
    return Number(value);
  }
  function semanticY(value, series) {
    const type = String((series && series.type) || '').toLowerCase();
    if (Array.isArray(value) && type === 'candlestick') return Number(value[1]);
    if (Array.isArray(value)) return Number(value[value.length - 1]);
    return Number(value);
  }
  function axisValues(seriesList, axisName) {
    const values = [];
    for (const series of asArray(seriesList)) {
      const data = asArray(series && series.data);
      for (let index = 0; index < data.length; index += 1) {
        const raw = data[index];
        const value = seriesDataValue(raw);
        const point = pointValue(value, index);
        const candidate = axisName === 'x' ? Number(point[0]) : semanticY(value, series);
        if (Number.isFinite(candidate)) values.push(candidate);
      }
    }
    return values;
  }
  function axisDomain(axis, labels, seriesList, axisName) {
    if (labels.length) return labels.map(item => String(item));
    if (axis && (axis.min != null || axis.max != null)) {
      return [axis.min != null ? axis.min : 'auto', axis.max != null ? axis.max : 'auto'];
    }
    const values = axisValues(seriesList, axisName);
    if (!values.length) return null;
    return [Math.min(...values), Math.max(...values)];
  }
  function dataZoomState(option, baseDomains) {
    const zooms = asArray(option.dataZoom).map((zoom, index) => ({
      index,
      type: zoom.type || '',
      start: zoom.start,
      end: zoom.end,
      startValue: zoom.startValue,
      endValue: zoom.endValue,
      xAxisIndex: zoom.xAxisIndex,
      yAxisIndex: zoom.yAxisIndex
    }));
    const xZoom = zooms.find(zoom => zoom.xAxisIndex == null || zoom.xAxisIndex === 0 || (Array.isArray(zoom.xAxisIndex) && zoom.xAxisIndex.includes(0)));
    const visibleDomains = { ...baseDomains };
    if (xZoom && Array.isArray(baseDomains.x) && baseDomains.x.length > 1) {
      visibleDomains.x = zoomedDomain(baseDomains.x, xZoom);
    }
    return { components: zooms, visible_axis_domains: visibleDomains };
  }
  function zoomedDomain(domain, zoom) {
    if (!Array.isArray(domain) || domain.length <= 1) return domain;
    const startPercent = Number(zoom.start);
    const endPercent = Number(zoom.end);
    const hasNarrowPercentRange = Number.isFinite(startPercent) && Number.isFinite(endPercent) && (startPercent > 0 || endPercent < 100);
    let startIndex = hasNarrowPercentRange ? null : valueIndex(domain, zoom.startValue);
    let endIndex = hasNarrowPercentRange ? null : valueIndex(domain, zoom.endValue);
    if (startIndex == null) {
      const start = Number.isFinite(startPercent) ? startPercent : 0;
      startIndex = Math.max(0, Math.min(domain.length - 1, Math.floor(start * (domain.length - 1) / 100)));
    }
    if (endIndex == null) {
      const end = Number.isFinite(endPercent) ? endPercent : 100;
      endIndex = Math.max(startIndex, Math.min(domain.length - 1, Math.ceil(end * (domain.length - 1) / 100)));
    }
    return domain.slice(startIndex, endIndex + 1);
  }
  function valueIndex(domain, value) {
    if (value == null) return null;
    const text = String(value);
    const index = domain.findIndex(item => String(item) === text);
    if (index >= 0) return index;
    const numeric = Number(value);
    if (Number.isFinite(numeric) && numeric >= 0 && numeric < domain.length) return Math.round(numeric);
    return null;
  }
  function seriesName(series, index) {
    return String((series && series.name) || `Series ${index + 1}`);
  }
  function legendName(item) {
    if (item && typeof item === 'object' && 'name' in item) return String(item.name);
    return String(item);
  }
  function legendState(option, seriesList) {
    const legend = asArray(option.legend)[0] || {};
    const rawData = asArray(legend.data);
    const names = rawData.length
      ? rawData.map(legendName)
      : asArray(seriesList).map((series, index) => seriesName(series, index));
    const selected = legend.selected || {};
    const hiddenSeries = names.filter(name => selected[name] === false);
    return { legend, names, selected, hiddenSeries };
  }
  function numericOffset(value, total, fallback) {
    if (typeof value === 'number') return value;
    const text = String(value == null ? '' : value).trim().toLowerCase();
    if (!text) return fallback;
    if (text.endsWith('%')) {
      const percent = Number(text.slice(0, -1));
      if (Number.isFinite(percent)) return total * percent / 100;
    }
    const numeric = Number(text);
    if (Number.isFinite(numeric)) return numeric;
    if (text === 'top' || text === 'left') return 8;
    if (text === 'bottom' || text === 'right') return total - 32;
    return fallback;
  }
  function transformedBBox(display, rect) {
    let bbox = null;
    let transform = null;
    try {
      bbox = display.getBoundingRect && display.getBoundingRect();
      transform = display.getComputedTransform && display.getComputedTransform();
    } catch (error) {
      bbox = null;
      transform = null;
    }
    if (!bbox) return null;
    const matrix = Array.isArray(transform) ? transform : [1, 0, 0, 1, 0, 0];
    const corners = [
      [bbox.x, bbox.y],
      [bbox.x + bbox.width, bbox.y],
      [bbox.x, bbox.y + bbox.height],
      [bbox.x + bbox.width, bbox.y + bbox.height]
    ].map(point => [
      rect.left + matrix[0] * point[0] + matrix[2] * point[1] + matrix[4],
      rect.top + matrix[1] * point[0] + matrix[3] * point[1] + matrix[5]
    ]);
    return [
      Math.min(...corners.map(point => point[0])),
      Math.min(...corners.map(point => point[1])),
      Math.max(...corners.map(point => point[0])),
      Math.max(...corners.map(point => point[1]))
    ];
  }
  function dataZoomLayout(chart, rect) {
    if (!chart || !chart.getZr) return {};
    let displayList = [];
    try {
      displayList = chart.getZr().storage.getDisplayList();
    } catch (error) {
      return {};
    }
    const handles = displayList
      .map(display => ({
        bbox: transformedBBox(display, rect),
        cursor: display && display.cursor,
        draggable: Boolean(display && display.draggable),
        type: display && display.type
      }))
      .filter(item => item.bbox && item.draggable && item.cursor === 'ew-resize' && item.type === 'path')
      .sort((left, right) => left.bbox[0] - right.bbox[0])
      .slice(0, 2);
    const track = displayList
      .map(display => ({
        bbox: transformedBBox(display, rect),
        cursor: display && display.cursor,
        type: display && display.type,
        fill: display && display.style && display.style.fill
      }))
      .filter(item => item.bbox && item.cursor === 'crosshair' && item.type === 'rect')
      .sort((left, right) => (right.bbox[2] - right.bbox[0]) - (left.bbox[2] - left.bbox[0]))[0];
    return {
      track_bbox: track ? track.bbox : null,
      handle_bboxes: handles.map(item => item.bbox),
      handle_centers: handles.map(item => [(item.bbox[0] + item.bbox[2]) / 2, (item.bbox[1] + item.bbox[3]) / 2])
    };
  }
  function zrenderLegendItems(chart, rect, state) {
    const names = state.names || [];
    if (!names.length || !chart || !chart.getZr) return [];
    let displayList = [];
    try {
      displayList = chart.getZr().storage.getDisplayList();
    } catch (error) {
      return [];
    }
    const legendBounds = [];
    try {
      const views = chart._componentsViews || [];
      for (const view of views) {
        if (!view || !view.__model || view.__model.mainType !== 'legend' || !view.group) continue;
        const groupRect = view.group.getBoundingRect && view.group.getBoundingRect();
        if (!groupRect) continue;
        legendBounds.push([
          rect.left + Number(view.group.x || 0) + Number(groupRect.x || 0) - 4,
          rect.top + Number(view.group.y || 0) + Number(groupRect.y || 0) - 4,
          rect.left + Number(view.group.x || 0) + Number(groupRect.x || 0) + Number(groupRect.width || 0) + 4,
          rect.top + Number(view.group.y || 0) + Number(groupRect.y || 0) + Number(groupRect.height || 0) + 4
        ]);
      }
    } catch (error) {
      legendBounds.length = 0;
    }
    const legend = state.legend || {};
    const itemWidth = Number(legend.itemWidth || 25);
    const items = [];
    for (const name of names) {
      const textDisplay = displayList.find(display => {
        const text = display && display.style && display.style.text;
        if (String(text || '') !== String(name)) return false;
        if (!legendBounds.length) return true;
        const bbox = transformedBBox(display, rect);
        if (!bbox) return false;
        const center = [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2];
        return legendBounds.some(bound => (
          center[0] >= bound[0] && center[0] <= bound[2] && center[1] >= bound[1] && center[1] <= bound[3]
        ));
      });
      const textBBox = textDisplay ? transformedBBox(textDisplay, rect) : null;
      if (!textBBox) continue;
      const bbox = [
        textBBox[0] - itemWidth - 8,
        textBBox[1] - 5,
        textBBox[2] + 8,
        textBBox[3] + 5
      ];
      const textClickPoint = [
        textBBox[0] + Math.min(8, Math.max(2, (textBBox[2] - textBBox[0]) / 4)),
        (textBBox[1] + textBBox[3]) / 2
      ];
      items.push({
        id: `legend_${name}`,
        type: 'legend',
        text: `legend ${name}`,
        name,
        bbox,
        center: textClickPoint,
        selected: state.selected[name] === false ? 'hidden' : 'visible',
        data: {
          role: 'legend',
          series: name,
          selected: state.selected[name] === false ? false : true
        },
        source: 'echarts_zrender_legend_probe'
      });
    }
    return items;
  }
  function legendItems(chart, rect, state) {
    const zrenderItems = zrenderLegendItems(chart, rect, state);
    if (zrenderItems.length) return zrenderItems;
    const names = state.names || [];
    if (!names.length) return [];
    const legend = state.legend || {};
    const orient = String(legend.orient || 'horizontal').toLowerCase();
    const itemGap = Number(legend.itemGap || 12);
    const itemHeight = 24;
    const itemWidths = names.map(name => Math.max(52, 28 + String(name).length * 8));
    const totalWidth = itemWidths.reduce((sum, width) => sum + width, 0) + Math.max(0, names.length - 1) * itemGap;
    const totalHeight = names.length * itemHeight + Math.max(0, names.length - 1) * itemGap;
    let x = rect.left + numericOffset(legend.left, rect.width, Math.max(8, (rect.width - totalWidth) / 2));
    let y = rect.top + numericOffset(legend.top, rect.height, 8);
    if (String(legend.left || '').toLowerCase() === 'center') x = rect.left + Math.max(8, (rect.width - totalWidth) / 2);
    if (String(legend.top || '').toLowerCase() === 'middle' || String(legend.top || '').toLowerCase() === 'center') {
      y = rect.top + Math.max(8, (rect.height - totalHeight) / 2);
    }
    if (String(legend.right || '').trim()) x = rect.right - totalWidth - numericOffset(legend.right, rect.width, 8);
    if (String(legend.bottom || '').trim()) y = rect.bottom - totalHeight - numericOffset(legend.bottom, rect.height, 8);
    const items = [];
    let cursorX = x;
    let cursorY = y;
    for (let index = 0; index < names.length; index += 1) {
      const name = names[index];
      const width = itemWidths[index];
      const bbox = [cursorX, cursorY, cursorX + width, cursorY + itemHeight];
      items.push({
        id: `legend_${name}`,
        type: 'legend',
        text: `legend ${name}`,
        name,
        bbox,
        center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
        selected: state.selected[name] === false ? 'hidden' : 'visible',
        data: {
          role: 'legend',
          series: name,
          selected: state.selected[name] === false ? false : true
        },
        source: 'echarts_legend_probe'
      });
      if (orient === 'vertical') {
        cursorY += itemHeight + itemGap;
      } else {
        cursorX += width + itemGap;
      }
    }
    return items;
  }
  function dataCoord(value, index, series, xAxis, yAxis) {
    const type = String((series && series.type) || '').toLowerCase();
    if (Array.isArray(value) && type === 'scatter') return value;
    if (Array.isArray(value) && type === 'candlestick') return [index, Number(value[1])];
    if (Array.isArray(value)) return value;
    const xType = axisType(xAxis, 'category');
    const yType = axisType(yAxis, 'value');
    if (type === 'bar' && xType === 'value' && yType === 'category') {
      return [Number(value), index];
    }
    return pointValue(value, index);
  }
  function firstCanvas(dom) {
    return dom && dom.querySelector ? dom.querySelector('canvas') : null;
  }
  const echartsObj = window.echarts;
  if (!echartsObj) {
    return { chart_library: 'echarts', instances: [], error: 'echarts_not_found' };
  }
  const candidates = Array.from(document.querySelectorAll('[_echarts_instance_], div, canvas'));
  const seen = new Set();
  const instances = [];
  for (const element of candidates) {
    let host = element;
    if (element.tagName && element.tagName.toLowerCase() === 'canvas') {
      host = element.parentElement || element;
    }
    if (!host || seen.has(host)) continue;
    let chart = null;
    try {
      chart = echartsObj.getInstanceByDom(host);
    } catch (error) {
      chart = null;
    }
    if (!chart || seen.has(chart.id || chart)) continue;
    seen.add(host);
    seen.add(chart.id || chart);
    const canvas = firstCanvas(host) || (host.tagName && host.tagName.toLowerCase() === 'canvas' ? host : null);
    if (!canvas) continue;
    const rect = canvas.getBoundingClientRect();
    const option = chart.getOption ? chart.getOption() : {};
    const xAxis = asArray(option.xAxis)[0] || {};
    const yAxis = asArray(option.yAxis)[0] || {};
    const seriesList = asArray(option.series);
    const labels = asArray(xAxis.data);
    const yLabels = asArray(yAxis.data);
    const axisDomains = {
      x: axisDomain(xAxis, labels, seriesList, 'x'),
      y: axisDomain(yAxis, yLabels, seriesList, 'y')
    };
    const dataZoom = dataZoomState(option, axisDomains);
    const dataZoomLayoutInfo = dataZoomLayout(chart, rect);
    const visibleAxisDomains = dataZoom.visible_axis_domains || axisDomains;
    const legend = legendState(option, seriesList);
    const marks = [];
    for (let seriesIndex = 0; seriesIndex < seriesList.length; seriesIndex += 1) {
      const series = seriesList[seriesIndex] || {};
      const seriesLabel = seriesName(series, seriesIndex);
      if (legend.hiddenSeries.includes(seriesLabel)) continue;
      const data = asArray(series.data);
      for (let dataIndex = 0; dataIndex < data.length; dataIndex += 1) {
        const raw = data[dataIndex];
        const value = seriesDataValue(raw);
        const coord = dataCoord(value, dataIndex, series, xAxis, yAxis);
        let localPoint = null;
        try {
          localPoint = chart.convertToPixel({ seriesIndex }, coord);
        } catch (error) {
          localPoint = null;
        }
        if (!Array.isArray(localPoint) || localPoint.length < 2) continue;
        const point = [Number(localPoint[0]) + rect.left, Number(localPoint[1]) + rect.top];
        if (point[0] < rect.left - 4 || point[0] > rect.right + 4 || point[1] < rect.top - 4 || point[1] > rect.bottom + 4) continue;
        const label = labels[dataIndex] != null ? String(labels[dataIndex]) : (yLabels[dataIndex] != null ? String(yLabels[dataIndex]) : String(dataIndex));
        const yValue = semanticY(value, series);
        let bbox = [point[0] - 7, point[1] - 7, point[0] + 7, point[1] + 7];
        if (String(series.type || '').toLowerCase() === 'bar') {
          let localBase = null;
          const horizontalBar = axisType(xAxis, 'category') === 'value' && axisType(yAxis, 'value') === 'category';
          try {
            localBase = chart.convertToPixel({ seriesIndex }, horizontalBar ? [0, coord[1]] : [coord[0], 0]);
          } catch (error) {
            localBase = null;
          }
          if (horizontalBar) {
            const baseX = Array.isArray(localBase) ? Number(localBase[0]) + rect.left : rect.left;
            const halfHeight = Math.max(8, Math.min(28, rect.height / Math.max(20, data.length * 4)));
            bbox = [Math.min(point[0], baseX), point[1] - halfHeight, Math.max(point[0], baseX), point[1] + halfHeight];
          } else {
            const baseY = Array.isArray(localBase) ? Number(localBase[1]) + rect.top : rect.bottom;
            const halfWidth = Math.max(8, Math.min(28, rect.width / Math.max(20, data.length * 4)));
            bbox = [point[0] - halfWidth, Math.min(point[1], baseY), point[0] + halfWidth, Math.max(point[1], baseY)];
          }
        }
        marks.push({
          id: `${markType(series)}_${seriesIndex}_${label}`,
          type: markType(series),
          bbox,
          center: String(series.type || '').toLowerCase() === 'bar'
            ? [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2]
            : point,
          color: series.itemStyle && series.itemStyle.color,
          label: `${label} ${Number.isFinite(yValue) ? yValue : value}`,
          value: Number.isFinite(yValue) ? yValue : value,
          x: label,
          y: Number.isFinite(yValue) ? yValue : value,
          raw_x: coord[0],
          raw_y: coord[1],
          series: seriesLabel,
          seriesIndex,
          dataIndex,
          source: 'echarts_convertToPixel'
        });
      }
    }
    instances.push({
      id: chart.id || String(instances.length),
      chart_type: chartType(seriesList[0] || {}),
      render_type: 'canvas',
      bbox: bboxToObject(rect),
      axis_domains: visibleAxisDomains,
      full_axis_domains: axisDomains,
      view_state: { axis_domain: visibleAxisDomains, data_zoom: dataZoom.components },
      control_state: { hiddenSeries: legend.hiddenSeries },
      legends: legendItems(chart, rect, legend),
      candidate_points: marks,
      option_summary: {
        series_count: seriesList.length,
        mark_count: marks.length,
        hidden_series: legend.hiddenSeries,
        use_utc: Boolean(option.useUTC),
        data_zoom_layout: dataZoomLayoutInfo,
        data_zoom: dataZoom.components,
      },
    });
  }
  return {
    chart_library: 'echarts',
    echarts_version: echartsObj.version || '',
    instances,
  };
}
"""


class EChartsProbe:
    """Probe live ECharts instances into newAgent probe_data."""

    def probe(self, page: Any) -> Dict[str, Any]:
        payloads: list[dict[str, Any]] = []
        try:
            payloads.append(page.evaluate(ECHARTS_PROBE_SCRIPT))
        except Exception as exc:
            payloads.append({"chart_library": "echarts", "instances": [], "error": str(exc)[:160]})

        for frame in getattr(page, "frames", []) or []:
            if frame == getattr(page, "main_frame", None):
                continue
            try:
                frame_payload = frame.evaluate(ECHARTS_PROBE_SCRIPT)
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
                "summary": {"chart_type": "unknown", "render_type": "canvas"},
                "elements": [],
                "visualization": {"chart_bounds": None, "candidate_points": []},
                "metadata": {
                    "chart_library": "echarts",
                    "echarts_version": payload.get("echarts_version", ""),
                    "error": payload.get("error", "echarts_instance_not_found"),
                    "source": "EChartsProbe",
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
        axes = self._axes(axis_domains)
        return {
            "summary": {
                "chart_type": instance.get("chart_type") or "unknown",
                "render_type": "canvas",
                "axis_domain": axis_domains or None,
                "control_state": control_state,
            },
            "control_state": control_state,
            "view_state": view_state,
            "axes": axes,
            "legends": legends,
            "elements": [
                {
                    "type": "canvas",
                    "bbox": instance.get("bbox"),
                    "source": "EChartsProbe.canvas",
                }
            ],
            "visualization": {
                "chart_bounds": instance.get("bbox"),
                "candidate_points": marks,
                "element_count": {
                    "canvas": 1,
                    "marks": len(marks),
                },
            },
            "metadata": {
                "chart_library": "echarts",
                "echarts_version": payload.get("echarts_version", ""),
                "instances": len(instances),
                "source": "EChartsProbe",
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
                for key in ("label", "value", "x", "y", "raw_x", "raw_y", "series", "seriesIndex", "dataIndex")
                if key in mark
            }
            marks.append(
                {
                    "id": str(mark.get("id") or f"echarts_mark_{index}"),
                    "type": normalized_type,
                    "bbox": mark.get("bbox"),
                    "center": mark.get("center"),
                    "fill": mark.get("color") or "#5470c6",
                    "stroke": None,
                    "text": str(mark.get("label") or "")[:120],
                    "source": mark.get("source") or "echarts_convertToPixel",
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
                    "id": str(legend.get("id") or f"echarts_legend_{index}"),
                    "text": str(legend.get("text") or legend.get("name") or "")[:120],
                    "name": str(legend.get("name") or legend.get("text") or "")[:120],
                    "bbox": legend.get("bbox"),
                    "center": legend.get("center"),
                    "selected": legend.get("selected"),
                    "source": legend.get("source") or "echarts_legend_probe",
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
            axes.append({"name": name, "domain": domain, "source": "EChartsProbe"})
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
            option_summary = instance.get("option_summary")
            if isinstance(option_summary, dict):
                layout = option_summary.get("data_zoom_layout")
                if isinstance(layout, dict):
                    layout["track_bbox"] = self._offset_bbox(layout.get("track_bbox"), dx, dy)
                    layout["handle_bboxes"] = [
                        self._offset_bbox(item, dx, dy) for item in layout.get("handle_bboxes") or []
                    ]
                    layout["handle_centers"] = [
                        self._offset_point(item, dx, dy) for item in layout.get("handle_centers") or []
                    ]
        return adjusted

    def _offset_bbox(self, bbox: Any, dx: float, dy: float) -> Any:
        if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
            return bbox
        return [float(bbox[0]) + dx, float(bbox[1]) + dy, float(bbox[2]) + dx, float(bbox[3]) + dy]

    def _offset_point(self, point: Any, dx: float, dy: float) -> Any:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            return point
        return [float(point[0]) + dx, float(point[1]) + dy]


__all__ = ["ECHARTS_PROBE_SCRIPT", "EChartsProbe"]
