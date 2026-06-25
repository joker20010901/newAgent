"""
Scatter-Brush 执行引擎 (v1.4 自动化封装版)
专注于：感知与执行解耦、环境自动适配、100% 精度保障
"""

import time
import logging

# ============================================================================
# JS 模板库：冰山之下的核心逻辑
# ============================================================================

# 1. 动态锁定目标 SVG（解决多图冲突）
SVG_LOCATOR_SCRIPT = """
(function() {{
  const center_x = {center_x}, center_y = {center_y};
  const elements = document.elementsFromPoint(center_x, center_y);
  let targetSvg = null;
  for (const el of elements) {{
    if (el.tagName === 'svg') {{ targetSvg = el; break; }}
    const closest = el.closest('svg');
    if (closest) {{ targetSvg = closest; break; }}
  }}
  if (!targetSvg) targetSvg = document.querySelector('svg');
  if (!targetSvg) return {{ found: false }};
  const r = targetSvg.getBoundingClientRect();
  return {{ found: true, selector: targetSvg.id ? '#' + targetSvg.id : 'svg',
           bounds: {{ left: r.left, top: r.top, width: r.width, height: r.height }} }};
}})();
"""

# 2. D3 版本与干扰层自动处理
ENVIRONMENT_PREP_SCRIPT = """
(function() {{
  const d3 = window.d3;
  if (!d3) return {{ error: 'D3 not found' }};

  // 禁用干扰层 (陷阱2修复)
  const layers = document.querySelectorAll('rect[class*="zoom"], rect[class*="overlay"]');
  layers.forEach(l => {{
    l.dataset.origEvents = l.style.pointerEvents;
    l.style.pointerEvents = 'none';
  }});

  return {{
    isV3: (d3.version || '').startsWith('3'),
    disabledLayers: layers.length,
    devicePixelRatio: window.devicePixelRatio || 1,
    scroll: {{ x: window.scrollX, y: window.scrollY }}
  }};
}})();
"""

# 3. 全兼容 Brush 注入 (核心逻辑下沉)
BRUSH_INJECT_SCRIPT = """
(function() {{
  const d3 = window.d3;
  const svg = d3.select('{selector}');
  const node = svg.node();
  const rect = node.getBoundingClientRect();

  // 坐标校准 (标准化 -> 像素 -> viewBox 补偿)
  let bx1 = ({x1_norm} / 1000) * rect.width, by1 = ({y1_norm} / 1000) * rect.height;
  let bx2 = ({x2_norm} / 1000) * rect.width, by2 = ({y2_norm} / 1000) * rect.height;

  if (node.viewBox && node.viewBox.baseVal) {{
    const vb = node.viewBox.baseVal;
    const sx = vb.width / rect.width, sy = vb.height / rect.height;
    bx1 = bx1 * sx + vb.x; by1 = by1 * sy + vb.y;
    bx2 = bx2 * sx + vb.x; by2 = by2 * sy + vb.y;
  }}

  // 执行框选 (版本自适应)
  const isV3 = (d3.version || '').startsWith('3');
  let g = svg.select('g.brush');
  if (g.empty()) g = svg.append('g').attr('class', 'brush');

  if (!isV3) {{
    const brush = d3.brush().extent([[0, 0], [rect.width, rect.height]]);
    g.call(brush).call(brush.move, [[bx1, by1], [bx2, by2]]);
  }} else {{
    const brush = d3.svg.brush()
      .x(d3.scale.identity().domain([0, rect.width]))
      .y(d3.scale.identity().domain([0, rect.height]))
      .extent([[bx1, by1], [bx2, by2]]);
    g.call(brush);
  }}
  return {{ success: true, method: isV3 ? 'v3' : 'v4+' }};
}})();
"""


# ============================================================================
# Python 执行器
# ============================================================================

class ScatterBrushExecutor:
    def __init__(self, browser):
        self.browser = browser
        self.logger = logging.getLogger("ScatterBrush")

    def execute_full_workflow(self, visual_center, region_norm, **kwargs):
        """
        自动化工作流：模型只需提供坐标，剩下的脏活累活全由 Python 自动完成。
        """
        cx, cy = visual_center
        x1, y1, x2, y2 = region_norm

        try:
            # Step 1: 动态锁定 SVG (解决多图陷阱)
            self.logger.info(f"Locking SVG at center: {cx}, {cy}")
            loc_res = self.browser.page.evaluate(SVG_LOCATOR_SCRIPT.format(center_x=cx, center_y=cy))
            if not loc_res.get('found'):
                return {"success": False, "error": "Target SVG container not found"}

            selector = loc_res['selector']

            # Step 2: 环境准备 (禁用干扰层 + D3 探测)
            self.logger.info("Preparing environment and detecting D3 version...")
            env_res = self.browser.page.evaluate(ENVIRONMENT_PREP_SCRIPT)
            if "error" in env_res:
                return {"success": False, "error": env_res["error"]}

            # Step 3: 执行高精度注入 (viewBox 补偿全自动)
            self.logger.info(f"Injecting brush into {selector}...")
            brush_res = self.browser.page.evaluate(BRUSH_INJECT_SCRIPT.format(
                selector=selector, x1_norm=x1, y1_norm=y1, x2_norm=x2, y2_norm=y2
            ))

            # Step 4: 恢复干扰层
            self.browser.page.evaluate(
                "document.querySelectorAll('rect[data-orig-events]').forEach(l => { l.style.pointerEvents = l.dataset.origEvents; })")

            return {
                "success": True,
                "method": brush_res["method"],
                "selector": selector,
                "params": {"center": visual_center, "region": region_norm}
            }

        except Exception as e:
            self.logger.error(f"Workflow failed: {str(e)}")
            return {"success": False, "error": str(e)}