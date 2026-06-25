"""
Scatter-Brush 执行脚本集合
包含所有核心的 JavaScript 脚本和 Python 执行器

v1.2 新增：
- SVG_LOCATOR_SCRIPT_TEMPLATE：基于 elementsFromPoint 的多SVG动态锁定
- D3_VERSION_DETECTION_SCRIPT：D3 v3/v4+ 版本探测
- BRUSH_SCRIPT_TEMPLATE：全兼容 brush 注入（消除 datum is not a function）
- ScatterBrushExecutor 新增 locate_svg() / detect_d3_version() / physical_mouse_fallback()
"""

# ============================================================================
# 脚本0：动态锁定目标SVG容器（Step 4.0）
#
# 解决页面存在多个 SVG 实例时（主图 + 缩略图）querySelector('svg') 选错节点的问题。
# center_x / center_y 为视觉分析出的目标区域中心点（屏幕像素坐标）。
# ============================================================================

SVG_LOCATOR_SCRIPT_TEMPLATE = """
(function() {{
  const center_x = {center_x};
  const center_y = {center_y};

  const elements = document.elementsFromPoint(center_x, center_y);
  let targetSvg = null;

  for (const el of elements) {{
    if (el.tagName === 'svg') {{
      targetSvg = el;
      break;
    }}
    const closest = el.closest('svg');
    if (closest) {{
      targetSvg = closest;
      break;
    }}
  }}

  // 未命中时降级
  if (!targetSvg) targetSvg = document.querySelector('svg');

  if (!targetSvg) return {{ found: false, error: 'No SVG element found' }};

  return {{
    found: true,
    id: targetSvg.id || null,
    className: targetSvg.className.baseVal || '',
    selector: targetSvg.id ? '#' + targetSvg.id : 'svg',
    bounds: (function() {{
      const r = targetSvg.getBoundingClientRect();
      return {{ left: r.left, top: r.top, width: r.width, height: r.height }};
    }})()
  }};
}})();
"""

# ============================================================================
# 脚本1：坐标校准（含 viewBox 比例修复 + devicePixelRatio 监控）
#
# ⚠️ 双重校准要求：
# - 必须在 Step 4（坐标校准阶段）执行一次
# - 必须在 Step 6（执行框选前）再执行一次
# - 对比两次结果的 svgBounds，若位移 > 5% 则使用第二次结果
# ============================================================================

CALIBRATION_SCRIPT = """
(function() {
  const svg = d3.select('svg');
  const svgNode = svg.node();

  if (!svgNode) {
    return { error: 'SVG not found' };
  }

  // 获取 SVG 相对于视口的位置
  const rect = svgNode.getBoundingClientRect();

  // ⚠️ 新增：检测 Windows 缩放导致的物理像素偏移
  const devicePixelRatio = window.devicePixelRatio || 1;
  const isScaled = devicePixelRatio !== 1;

  if (isScaled) {
    console.warn('Detected display scaling:', devicePixelRatio);
    console.warn('Physical pixels may differ from CSS pixels');
  }

  // 检测 viewBox 比例
  let viewBoxScale = { x: 1, y: 1 };
  let viewBoxInfo = null;

  if (svgNode.viewBox && svgNode.viewBox.baseVal) {
    const viewBox = svgNode.viewBox.baseVal;
    viewBoxInfo = {
      x: viewBox.x,
      y: viewBox.y,
      width: viewBox.width,
      height: viewBox.height
    };

    viewBoxScale.x = viewBox.width / rect.width;
    viewBoxScale.y = viewBox.height / rect.height;

    console.log('ViewBox detected:', viewBoxInfo);
    console.log('ViewBox scale:', viewBoxScale);
  }

  // 获取 SVG 的所有父容器的偏移
  let element = svgNode;
  let totalOffsetX = 0;
  let totalOffsetY = 0;
  const offsetChain = [];

  while (element && element !== document.body) {
    const style = window.getComputedStyle(element);
    const paddingLeft = parseFloat(style.paddingLeft) || 0;
    const paddingTop = parseFloat(style.paddingTop) || 0;
    const marginLeft = parseFloat(style.marginLeft) || 0;
    const marginTop = parseFloat(style.marginTop) || 0;
    const borderLeft = parseFloat(style.borderLeftWidth) || 0;
    const borderTop = parseFloat(style.borderTopWidth) || 0;

    const offsetX = paddingLeft + marginLeft + borderLeft;
    const offsetY = paddingTop + marginTop + borderTop;

    totalOffsetX += offsetX;
    totalOffsetY += offsetY;

    offsetChain.push({
      tag: element.tagName,
      class: element.className,
      padding: { left: paddingLeft, top: paddingTop },
      margin: { left: marginLeft, top: marginTop },
      border: { left: borderLeft, top: borderTop }
    });

    element = element.parentElement;
  }

  return {
    svgBounds: {
      left: rect.left,
      top: rect.top,
      width: rect.width,
      height: rect.height
    },
    containerOffset: {
      x: totalOffsetX,
      y: totalOffsetY
    },
    viewportOffset: {
      x: window.scrollX,
      y: window.scrollY
    },
    viewBox: viewBoxInfo,
    viewBoxScale: viewBoxScale,
    devicePixelRatio: devicePixelRatio,
    isScaled: isScaled,
    offsetChain: offsetChain,
    timestamp: Date.now()  // 用于双重校准时的时间戳对比
  };
})();
"""

# ============================================================================
# 脚本2：环境检测
# ============================================================================

ENVIRONMENT_DETECTION_SCRIPT = """
(function() {
  const circleCount = document.querySelectorAll('circle').length;

  if (circleCount === 0) {
    // 尝试检测 Canvas
    const canvas = document.querySelector('canvas');
    if (canvas) {
      return {
        renderMethod: 'canvas',
        hasCanvas: true,
        canvasSize: {
          width: canvas.width,
          height: canvas.height
        }
      };
    }

    // 尝试检测 ECharts 实例
    if (window.echarts) {
      const instances = window.echarts.getInstanceByDom(document.querySelector('div[_echarts_instance_]'));
      if (instances) {
        const option = instances.getOption();
        return {
          renderMethod: 'echarts',
          hasECharts: true,
          seriesCount: option.series ? option.series.length : 0,
          dataPoints: option.series ? option.series[0].data.length : 0
        };
      }
    }

    // 尝试检测其他图表库
    if (window.plotly) {
      return {
        renderMethod: 'plotly',
        hasPlotly: true
      };
    }

    return {
      renderMethod: 'unknown',
      circleCount: 0,
      warning: 'No DOM circle elements found, cannot perform deep scan'
    };
  }

  return {
    renderMethod: 'svg',
    circleCount: circleCount
  };
})();
"""

# ============================================================================
# 脚本3：干扰层检测与禁用
# ============================================================================

DISABLE_INTERFERENCE_SCRIPT = """
(function() {
  const svg = d3.select('svg');

  const interferenceSelectors = [
    'rect[class*="zoom"]',
    'rect[class*="overlay"]',
    'g[class*="zoom"]',
    'g[class*="brush-overlay"]',
    'rect.overlay',
    'g.zoom'
  ];

  const interferingLayers = [];

  interferenceSelectors.forEach(selector => {
    svg.selectAll(selector).each(function() {
      const layer = this;
      const originalPointerEvents = layer.style.pointerEvents;
      const originalCursor = layer.style.cursor;

      layer.dataset.originalPointerEvents = originalPointerEvents;
      layer.dataset.originalCursor = originalCursor;
      layer.style.pointerEvents = 'none';
      layer.style.cursor = 'auto';

      interferingLayers.push({
        selector: selector,
        tag: layer.tagName,
        class: layer.className.baseVal || layer.className,
        originalPointerEvents: originalPointerEvents
      });
    });
  });

  console.log(`Disabled pointer-events on ${interferingLayers.length} interfering layers`);

  return {
    disabled: interferingLayers.length,
    layers: interferingLayers
  };
})();
"""

# ============================================================================
# 脚本3.5：D3 版本探测（Step 5.3）
#
# ⚠️ 必须在 Step 6 之前执行，返回的 isV3 决定 brush 注入走哪条分支。
# 若 hasBrush=False 且 hasSvgBrush=False，说明非D3图表，触发物理鼠标降级。
# ============================================================================

D3_VERSION_DETECTION_SCRIPT = """
(function() {
  const d3 = window.d3;
  if (!d3) {
    return { error: 'D3 not found', isV3: false, hasBrush: false, hasSvgBrush: false };
  }
  const version = d3.version || 'unknown';
  const isV3 = version.startsWith('3');
  return {
    version: version,
    isV3: isV3,
    hasBrush: !!d3.brush,
    hasSvgBrush: !!(d3.svg && d3.svg.brush)
  };
})();
"""

# ============================================================================
# 脚本4：恢复干扰层
# ============================================================================

RESTORE_INTERFERENCE_SCRIPT = """
(function() {
  const svg = d3.select('svg');

  const interferenceSelectors = [
    'rect[class*="zoom"]',
    'rect[class*="overlay"]',
    'g[class*="zoom"]',
    'g[class*="brush-overlay"]',
    'rect.overlay',
    'g.zoom'
  ];

  let restored = 0;

  interferenceSelectors.forEach(selector => {
    svg.selectAll(selector).each(function() {
      const layer = this;
      const originalPointerEvents = layer.dataset.originalPointerEvents || 'auto';
      const originalCursor = layer.dataset.originalCursor || 'auto';

      layer.style.pointerEvents = originalPointerEvents;
      layer.style.cursor = originalCursor;

      delete layer.dataset.originalPointerEvents;
      delete layer.dataset.originalCursor;

      restored++;
    });
  });

  console.log(`Restored pointer-events on ${restored} layers`);
  return { restored: restored };
})();
"""

# ============================================================================
# 脚本5：全兼容 D3 Brush 注入（v1.2 重写，Step 6.2）
#
# 核心修复：
# - 不依赖 datum()，消除 "datum is not a function" 报错
# - 自动判断 D3 v3 / v4+ 分支，无需外部传入 isV3
# - viewBox 缩放在注入内部处理
# - SVG 选择器支持通过 svg_selector 参数精确定位（来自 Step 4.0）
# ============================================================================

BRUSH_SCRIPT_TEMPLATE = """
(function() {{
  try {{
    // ════════════════════════════════════════════════════════════════
    // 强制执行协议 规则2：版本检测完全内嵌，禁止外部传参绕过。
    // "d3.brush is not a function" = 此检测被跳过的直接证据。
    // ════════════════════════════════════════════════════════════════
    const d3 = window.d3;
    if (!d3) return {{ success: false, error: 'D3 not defined' }};

    const d3Version = d3.version || 'unknown';
    const isV3     = d3Version.startsWith('3');
    const hasV4    = !!d3.brush;
    const hasV3    = !!(d3.svg && d3.svg.brush);

    if (!hasV4 && !hasV3) {{
      return {{ success: false,
               error: 'No compatible D3 brush API found. Use physical_mouse_fallback.',
               d3Version: d3Version }};
    }}

    // SVG 选择器（来自 Step 4.0 locate_svg），默认回退到 'svg'
    const svgSelector = '{svg_selector}' || 'svg';
    const svgNode = document.querySelector(svgSelector);
    if (!svgNode) return {{ success: false, error: 'SVG not found: ' + svgSelector }};

    const svg  = d3.select(svgNode);
    const rect = svgNode.getBoundingClientRect();

    // 屏幕坐标 → SVG 相对坐标（来自 Python Step 4.4）
    let bx1 = {screen_x1} - rect.left;
    let by1 = {screen_y1} - rect.top;
    let bx2 = {screen_x2} - rect.left;
    let by2 = {screen_y2} - rect.top;

    // 应用 viewBox 缩放
    if (svgNode.viewBox && svgNode.viewBox.baseVal) {{
      const vb = svgNode.viewBox.baseVal;
      const sx = vb.width / rect.width, sy = vb.height / rect.height;
      bx1 = bx1 * sx + vb.x; by1 = by1 * sy + vb.y;
      bx2 = bx2 * sx + vb.x; by2 = by2 * sy + vb.y;
      console.log('viewBox scale applied:', sx, sy);
    }}

    console.log('D3', d3Version, '| isV3:', isV3, '| brush coords:', bx1, by1, bx2, by2);

    let brushG = svg.select('g.brush');
    if (brushG.empty()) brushG = svg.append('g').attr('class', 'brush');

    if (!isV3 && hasV4) {{
      // ── D3 v4+：不使用 datum()，直接 call brush.move ──
      const brush = d3.brush().extent([[0, 0], [rect.width, rect.height]]);
      brushG.call(brush).call(brush.move, [[bx1, by1], [bx2, by2]]);
    }} else if (isV3 && hasV3) {{
      // ── D3 v3 ──
      const brush = d3.svg.brush()
        .x(d3.scale.identity().domain([0, rect.width]))
        .y(d3.scale.identity().domain([0, rect.height]))
        .extent([[bx1, by1], [bx2, by2]]);
      brushG.call(brush);
    }}

    return {{
      success: true,
      method: isV3 ? 'd3v3_brush' : 'd3v4_brush',
      d3Version: d3Version,
      selection: [[bx1, by1], [bx2, by2]],
      svgSelector: svgSelector
    }};

  }} catch (e) {{
    console.error('Brush execution error:', e);
    return {{ success: false, error: e.toString(), stack: e.stack }};
  }}
}})();
"""

# ============================================================================
# 脚本6：全兼容深度扫描（v1.3 重写）
#
# 三大修复：
# ① getComputedStyle 替代 getAttribute('fill')，解决 CSS 定义颜色不可见问题
# ② 支持 circle / path / rect / ellipse 多元素类型
# ③ RGB 语义化分类器：统一处理 rgb() / hex / named color，输出可读色名
#
# 参数：
#   x1/y1/x2/y2     - 扫描区域屏幕坐标
#   sample_stride   - 采样步长（由调用方按任务类型传入）
#   max_points      - 全局补全扫描上限
# ============================================================================

DEEP_SCAN_SCRIPT_TEMPLATE = """
(function() {{
  const x1 = {x1}, y1 = {y1}, x2 = {x2}, y2 = {y2};
  const sampleStride = {sample_stride};
  const maxPointsToScan = {max_points};

  // ────────────────────────────────────────────────────────────────
  // ① RGB 语义化颜色分类器（v1.5 改为相对主导分量判断）
  //
  //  旧方案（绝对阈值）的缺陷：
  //    rgb(140, 20, 20) → r=140 不满足 r>150 → 归为 'unknown'
  //    但视觉上这是明确的深红色，VLM 能识别但脚本不认。
  //
  //  新方案（相对主导分量）：
  //    r 是主导分量 && r-g > 30 && r-b > 30 → 归为 'red'
  //    rgb(140,20,20)：140-20=120>30 ✓ → 'red'
  //
  //  注意：classifyColor 的结果仍只是 suggested_dominant（参考值）。
  //  最终颜色裁定权由 VLM 持有（规则3：用户意图 > VLM 裁定 > 脚本阈值）。
  // ────────────────────────────────────────────────────────────────
  function classifyColor(computedFill) {{
    if (!computedFill || computedFill === 'none' || computedFill === 'transparent') return null;
    const nums = computedFill.match(/\d+/g);
    if (!nums || nums.length < 3) return computedFill;
    const r = parseInt(nums[0]), g = parseInt(nums[1]), b = parseInt(nums[2]);
    const maxVal = Math.max(r, g, b);
    const minVal = Math.min(r, g, b);

    // 无彩色系（饱和度极低）
    if (maxVal - minVal < 30) {{
      if (maxVal > 200) return 'white';
      if (maxVal <  60) return 'black';
      return 'gray';
    }}

    // 相对主导分量判断（解决暗色系归 unknown 问题）
    const GAP = 30;  // 主导分量至少比其他分量大 GAP
    if (r >= g && r >= b && r - g > GAP && r - b > GAP) {{
      // 红色系：区分纯红 / 橙 / 黄
      if (g > 150) return 'yellow';
      if (g > 80)  return 'orange';
      return 'red';
    }}
    if (g >= r && g >= b && g - r > GAP && g - b > GAP) return 'green';
    if (b >= r && b >= g && b - r > GAP && b - g > GAP) return 'blue';

    // 双分量主导
    if (r > 100 && b > 100 && r - g > GAP && b - g > GAP) return 'purple';
    if (g > 100 && b > 100 && g - r > GAP && b - r > GAP) return 'cyan';

    // 无法归类：返回精简 rgb 字符串，供 VLM 裁定
    return `rgb(${{r}},${{g}},${{b}})`;
  }}

  // ────────────────────────────────────────────────────────────────
  // ② 元素中心坐标（circle/path/rect 统一接口）
  //    优先级：cx/cy 属性 > getBBox() > getBoundingClientRect()
  // ────────────────────────────────────────────────────────────────
  function getElementCenter(el) {{
    const cx = parseFloat(el.getAttribute('cx'));
    const cy = parseFloat(el.getAttribute('cy'));
    if (!isNaN(cx) && !isNaN(cy)) return {{ cx, cy }};

    try {{
      const bbox = el.getBBox();
      if (bbox.width > 0 || bbox.height > 0) {{
        return {{ cx: bbox.x + bbox.width / 2, cy: bbox.y + bbox.height / 2 }};
      }}
    }} catch (e) {{}}

    const rect = el.getBoundingClientRect();
    return {{ cx: rect.left + rect.width / 2, cy: rect.top + rect.height / 2 }};
  }}

  // ────────────────────────────────────────────────────────────────
  // ③ 颜色提取（核心修复：getComputedStyle 替代 getAttribute）
  //    getAttribute('fill') 在 CSS 定义颜色时返回 null → 统计归零
  //    getComputedStyle 始终返回浏览器计算后的真实值
  // ────────────────────────────────────────────────────────────────
  function getElementColor(el) {{
    const computed = window.getComputedStyle(el).fill;
    if (computed && computed !== 'none') return computed;
    return el.getAttribute('fill') || 'none';  // 降级：读 HTML 属性
  }}

  // ────────────────────────────────────────────────────────────────
  // 支持的图形元素标签集合（不仅仅是 circle）
  // ────────────────────────────────────────────────────────────────
  const MARKER_TAGS = new Set(['circle', 'path', 'rect', 'ellipse', 'polygon']);

  // ────────────────────────────────────────────────────────────────
  // Phase 1：elementsFromPoint 均匀采样
  // ────────────────────────────────────────────────────────────────
  const samples = [];
  for (let x = x1; x <= x2; x += sampleStride) {{
    for (let y = y1; y <= y2; y += sampleStride) {{
      samples.push({{ x, y }});
    }}
  }}
  console.log(`Deep scan: ${{samples.length}} sample points, stride=${{sampleStride}}`);

  const seenElements = new Set();
  const sampledPoints = [];
  const colorDistribution = {{}};
  let totalPointsInRegion = 0;

  samples.forEach(sample => {{
    const elements = document.elementsFromPoint(sample.x, sample.y);
    elements.forEach(el => {{
      if (!MARKER_TAGS.has(el.tagName.toLowerCase())) return;
      if (seenElements.has(el)) return;
      seenElements.add(el);

      const center = getElementCenter(el);
      if (center.cx < x1 || center.cx > x2 || center.cy < y1 || center.cy > y2) return;

      const rawFill = getElementColor(el);
      const color = classifyColor(rawFill) || 'unknown';

      sampledPoints.push({{ cx: center.cx, cy: center.cy, color, rawFill, tag: el.tagName }});
      colorDistribution[color] = (colorDistribution[color] || 0) + 1;
      totalPointsInRegion++;
    }});
  }});

  // ────────────────────────────────────────────────────────────────
  // Phase 2：补全扫描（采样不足时，全局 querySelectorAll 兜底）
  // ────────────────────────────────────────────────────────────────
  if (sampledPoints.length < 10) {{
    console.log('Sample count < 10, falling back to full querySelectorAll scan');
    const allMarkers = document.querySelectorAll('circle, path, rect, ellipse');
    let scanned = 0;

    for (const el of allMarkers) {{
      if (scanned >= maxPointsToScan) break;
      if (seenElements.has(el)) continue;
      seenElements.add(el);

      const center = getElementCenter(el);
      if (center.cx < x1 || center.cx > x2 || center.cy < y1 || center.cy > y2) continue;

      const rawFill = getElementColor(el);
      const color = classifyColor(rawFill) || 'unknown';

      sampledPoints.push({{ cx: center.cx, cy: center.cy, color, rawFill, tag: el.tagName }});
      colorDistribution[color] = (colorDistribution[color] || 0) + 1;
      totalPointsInRegion++;
      scanned++;
    }}
    console.log(`Full scan completed: ${{scanned}} additional elements scanned`);
  }}

  // ────────────────────────────────────────────────────────────────
  // 找出主色
  // ────────────────────────────────────────────────────────────────
  let dominantColor = null, maxCount = 0;
  for (const [color, count] of Object.entries(colorDistribution)) {{
    if (count > maxCount) {{ maxCount = count; dominantColor = color; }}
  }}

  return {{
    total_points: totalPointsInRegion,
    sampled_points: sampledPoints.length,
    color_distribution: colorDistribution,
    dominant_color: dominantColor,
    dominant_color_count: maxCount,
    points_sample: sampledPoints.slice(0, 10),
    scan_method: sampledPoints.length >= 10 ? 'elementsFromPoint_sampling' : 'full_scan_limited',
    sample_stride: sampleStride
  }};
}})();
"""

# ============================================================================
# Python 执行器类
# ============================================================================

class CriticalError(Exception):
    """
    不可恢复错误，必须终止任务并向用户上报。
    禁止在外层被 try-except 静默吞掉。
    触发场景：浏览器 Tab 丢失、页面报错（OAuth/网关）、空白页面。
    """
    pass


class ScatterBrushExecutor:
    """scatter-brush 执行引擎（v1.4）"""

    # 物理降级精度红线（双重校准 svgBounds 位移超过此比例时触发）
    PHYSICAL_FALLBACK_DRIFT_THRESHOLD = 0.10
    # 嵌套 transform 超过此层数时触发降级
    PHYSICAL_FALLBACK_TRANSFORM_DEPTH = 3
    # 置信度下限
    MIN_CONFIDENCE = 0.5
    # 熔断阈值：连续不可达错误次数超过此值时触发 CriticalError（规则4）
    CIRCUIT_BREAKER_THRESHOLD = 2
    # 触发熔断的错误关键词
    _CIRCUIT_BREAKER_PATTERNS = [
        'unavailable', 'target closed', 'session closed',
        'net::err_', 'connection refused', 'execution context'
    ]

    def __init__(self, browser, logger=None):
        self.browser = browser
        self.logger = logger or self._default_logger()
        self._svg_selector = 'svg'          # 由 locate_svg() 更新
        self._consecutive_unavailable = 0   # 熔断计数器

    def _default_logger(self):
        import logging
        return logging.getLogger(__name__)

    # ------------------------------------------------------------------
    # 环境健康检查（v1.4 新增）——物理降级前的死循环防护
    # ------------------------------------------------------------------

    # 触发 CriticalError 的页面错误特征
    _ERROR_INDICATORS = ['401', '403', '404', '500', 'oauth', 'error',
                         'gateway', 'timeout', '错误', '失败', 'unavailable']

    def _check_browser_health(self):
        """
        检查浏览器 Tab 是否存活、页面是否处于错误状态。
        任何异常均抛出 CriticalError —— 调用方不得 catch，必须终止任务。

        防护目标：
          物理降级失败 → error-recovery 重开页面 → 页面仍失效 → 再次降级 → 无限循环

        熔断机制（规则4）：
          连续 CIRCUIT_BREAKER_THRESHOLD 次触发熔断错误 → 提前 CriticalError
        """
        try:
            title = self.browser.page.title()
            url = self.browser.page.url or ''
        except Exception as e:
            self._consecutive_unavailable += 1
            if self._consecutive_unavailable >= self.CIRCUIT_BREAKER_THRESHOLD:
                raise CriticalError(
                    f"CIRCUIT BREAKER TRIGGERED after {self._consecutive_unavailable} "
                    f"consecutive failures. Browser tab unavailable: {e}"
                )
            raise CriticalError(f"Browser tab unavailable (tab may have been closed): {e}")

        if not title and not url:
            self._consecutive_unavailable += 1
            raise CriticalError("Browser health check failed: blank page, no title and no URL")

        title_lower = title.lower()
        url_lower = url.lower()
        for indicator in self._ERROR_INDICATORS:
            if indicator in title_lower or indicator in url_lower:
                self._consecutive_unavailable += 1
                if self._consecutive_unavailable >= self.CIRCUIT_BREAKER_THRESHOLD:
                    raise CriticalError(
                        f"CIRCUIT BREAKER TRIGGERED after {self._consecutive_unavailable} "
                        f"consecutive errors. Indicator '{indicator}' in title='{title}'"
                    )
                raise CriticalError(
                    f"Browser health check failed: error indicator '{indicator}' "
                    f"detected in title='{title}', url='{url}'"
                )

        # 健康：重置熔断计数器
        self._consecutive_unavailable = 0
        self.logger.info(f"Browser health check passed: title='{title}', url='{url}'")

    # ------------------------------------------------------------------
    # Step 4.0：动态锁定目标 SVG（v1.2 新增，v1.4 增加强制校验）
    # ------------------------------------------------------------------

    def locate_svg(self, center_x, center_y):
        """
        通过视觉中心点 elementsFromPoint 锁定真实 SVG 容器。
        返回 selector 供后续步骤使用，同时更新 self._svg_selector。
        """
        script = SVG_LOCATOR_SCRIPT_TEMPLATE.format(
            center_x=center_x,
            center_y=center_y
        )
        result = self.browser.page.evaluate(script)
        self.logger.info(f"SVG locator result: {result}")

        if result and result.get('found'):
            self._svg_selector = result.get('selector', 'svg')
        else:
            self.logger.warning("SVG locator failed, falling back to 'svg'")
            self._svg_selector = 'svg'

        return result

    # ------------------------------------------------------------------
    # Step 1：坐标校准
    # ------------------------------------------------------------------

    def calibrate_coordinates(self):
        """步骤1：坐标校准"""
        result = self.browser.page.evaluate(CALIBRATION_SCRIPT)
        self.logger.info(f"Coordinate calibration result: {result}")
        return result

    # ------------------------------------------------------------------
    # Step 2：环境检测
    # ------------------------------------------------------------------

    def detect_environment(self):
        """步骤2：环境检测"""
        result = self.browser.page.evaluate(ENVIRONMENT_DETECTION_SCRIPT)
        self.logger.info(f"Environment detection result: {result}")
        return result

    # ------------------------------------------------------------------
    # Step 3：禁用 / 恢复干扰层
    # ------------------------------------------------------------------

    def disable_interference(self):
        """步骤3：禁用干扰层"""
        result = self.browser.page.evaluate(DISABLE_INTERFERENCE_SCRIPT)
        self.logger.info(f"Disabled interference layers: {result}")
        return result

    def restore_interference(self):
        """步骤4：恢复干扰层"""
        result = self.browser.page.evaluate(RESTORE_INTERFERENCE_SCRIPT)
        self.logger.info(f"Restored interference layers: {result}")
        return result

    # ------------------------------------------------------------------
    # Step 5.3：D3 版本探测（v1.2 新增）
    # ------------------------------------------------------------------

    def detect_d3_version(self):
        """
        探测页面 D3 版本。
        返回 { version, isV3, hasBrush, hasSvgBrush }。
        若 hasBrush=False 且 hasSvgBrush=False，应触发物理降级。
        """
        result = self.browser.page.evaluate(D3_VERSION_DETECTION_SCRIPT)
        self.logger.info(f"D3 version detection result: {result}")
        return result

    # ------------------------------------------------------------------
    # Step 6.2：执行框选（v1.2 重写，支持精确 SVG 选择器）
    # ------------------------------------------------------------------

    def execute_brush(self, region_pixel, svg_selector=None):
        """
        步骤5：执行框选（D3 v3/v4+ 自适应，消除 datum 错误）。
        捕获网络级错误并递增熔断计数器；连续失败达阈值时抛出 CriticalError。
        """
        x1, y1, x2, y2 = region_pixel
        selector = svg_selector or self._svg_selector or 'svg'

        brush_script = BRUSH_SCRIPT_TEMPLATE.format(
            screen_x1=x1,
            screen_y1=y1,
            screen_x2=x2,
            screen_y2=y2,
            svg_selector=selector
        )

        try:
            result = self.browser.page.evaluate(brush_script)
        except Exception as e:
            err_lower = str(e).lower()
            is_circuit_trigger = any(p in err_lower for p in self._CIRCUIT_BREAKER_PATTERNS)
            if is_circuit_trigger:
                self._consecutive_unavailable += 1
                if self._consecutive_unavailable >= self.CIRCUIT_BREAKER_THRESHOLD:
                    raise CriticalError(
                        f"CIRCUIT BREAKER TRIGGERED: {self._consecutive_unavailable} "
                        f"consecutive evaluate() failures. Last error: {e}"
                    )
            self.logger.error(f"Brush evaluate() failed: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}

        # evaluate() 成功：重置熔断计数器
        self._consecutive_unavailable = 0
        self.logger.info(f"Brush execution result: {result}")
        return result

    # ------------------------------------------------------------------
    # 物理鼠标降级（v1.2 新增，v1.4 增加健康检查防死循环）
    # ------------------------------------------------------------------

    def physical_mouse_fallback(self, screen_coords, confidence):
        """
        精度红线触发时的物理鼠标降级。
        screen_coords: (x1, y1, x2, y2) 屏幕像素坐标。
        返回更新后的 (result, confidence)。

        ⚠️ 执行前强制健康检查：若 Tab 丢失或页面报错，抛出 CriticalError
        终止任务，防止"降级失败 → 重开页面 → 再次降级"的死循环。
        """
        # 健康检查——CriticalError 不在此处捕获，由上层直接终止任务
        self._check_browser_health()

        try:
            import pyautogui
            x1, y1, x2, y2 = screen_coords
            self.logger.warning(
                f"Physical mouse fallback triggered: drag ({x1},{y1}) -> ({x2},{y2})"
            )
            pyautogui.moveTo(x1, y1, duration=0.2)
            pyautogui.dragTo(x2, y2, duration=0.5, button='left')

            new_confidence = max(confidence - 0.1, self.MIN_CONFIDENCE)
            return {
                'success': True,
                'execution_method': 'physical_mouse_fallback',
                'selection': [x1, y1, x2, y2]
            }, new_confidence

        except CriticalError:
            raise  # CriticalError 必须透传，不得吞掉
        except Exception as e:
            self.logger.error(f"Physical mouse fallback failed: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}, confidence

    # ------------------------------------------------------------------
    # 精度红线判断（v1.2 新增）
    # ------------------------------------------------------------------

    def _should_use_physical_fallback(self, calibration_1, calibration_2, d3_info):
        """
        检查是否应触发物理降级。
        1. 双重校准坐标漂移 > 10%
        2. D3 探测失败（非D3图表）
        3. 嵌套 transform 超过 3 层
        """
        # 条件1：D3 不可用
        if d3_info and not d3_info.get('hasBrush') and not d3_info.get('hasSvgBrush'):
            self.logger.warning("Physical fallback: D3 brush not available")
            return True

        # 条件2：坐标漂移
        if calibration_1 and calibration_2:
            b1 = calibration_1.get('svgBounds', {})
            b2 = calibration_2.get('svgBounds', {})
            w = b1.get('width', 1)
            drift = abs(b1.get('left', 0) - b2.get('left', 0)) / max(w, 1)
            if drift > self.PHYSICAL_FALLBACK_DRIFT_THRESHOLD:
                self.logger.warning(f"Physical fallback: coordinate drift {drift:.1%} > 10%")
                return True

        # 条件3：嵌套 transform 层数
        if calibration_1:
            chain = calibration_1.get('offsetChain', [])
            if len(chain) > self.PHYSICAL_FALLBACK_TRANSFORM_DEPTH:
                self.logger.warning(
                    f"Physical fallback: deep transform nesting ({len(chain)} layers)"
                )
                return True

        return False

    # ------------------------------------------------------------------
    # Step 7：深度扫描（v1.3：getComputedStyle + 多元素 + 语义色彩）
    # ------------------------------------------------------------------

    # 按任务类型预设采样步长（像素）
    _STRIDE_BY_TASK = {
        'outlier':          10,   # 异常检测：极细，点对点
        'anomaly_detection':10,
        'color_filtering':  20,   # 颜色筛选：深度，避免杂色
        'density_analysis': 30,   # 密度分析：中等
        'feature_analysis': 50,   # 特征/语义：中等
        'drill-down':      100,   # 钻取：快速，无需精确验证
    }
    _DEFAULT_STRIDE = 50

    def deep_scan(self, region_pixel, task_types=None, max_points=10000):
        """
        深度扫描（v1.3）。
        task_types: list，用于自动选择采样步长，如 ['color_filtering']。
        """
        x1, y1, x2, y2 = region_pixel

        # 按任务类型选步长（取最小值，即最严格要求）
        stride = self._DEFAULT_STRIDE
        if task_types:
            strides = [self._STRIDE_BY_TASK[t] for t in task_types if t in self._STRIDE_BY_TASK]
            if strides:
                stride = min(strides)
        self.logger.info(f"Deep scan stride: {stride}px (task_types={task_types})")

        scan_script = DEEP_SCAN_SCRIPT_TEMPLATE.format(
            x1=x1, y1=y1, x2=x2, y2=y2,
            sample_stride=stride,
            max_points=max_points
        )

        result = self.browser.page.evaluate(scan_script)
        self.logger.info(f"Deep scan result: {result}")
        return result

    # ------------------------------------------------------------------
    # 完整工作流（v1.2 更新）
    # ------------------------------------------------------------------

    def execute_full_workflow(self, region_norm, visual_center=None,
                             enable_color_filter=True, task_types=None):
        """
        完整工作流（v1.4）。
        visual_center: (cx, cy) Step 3 输出的目标区域中心点屏幕坐标（强制必需）。
                       缺失时提前报错，禁止静默降级为 querySelector('svg')。
        """
        # v1.4：visual_center 强制校验——静默回退会重新引入多SVG冲突陷阱
        if visual_center is None:
            raise ValueError(
                "visual_center is required (Step 3 must output center_pixel before Step 4.0). "
                "Do NOT silently fall back to querySelector('svg')."
            )
        confidence = 0.95
        try:
            # Step 4.0：动态锁定 SVG（若提供了视觉中心点）
            if visual_center:
                self.locate_svg(*visual_center)

            # Step 1：坐标校准（第一次）
            calibration_1 = self.calibrate_coordinates()

            # Step 2：环境检测
            env = self.detect_environment()

            # Step 5.3：D3 版本探测
            d3_info = self.detect_d3_version()

            # Step 3：禁用干扰层
            self.disable_interference()

            try:
                # Step 1（第二次）：执行前重新校准，检测布局变化
                calibration_2 = self.calibrate_coordinates()

                # 判断是否触发物理降级
                use_physical = self._should_use_physical_fallback(
                    calibration_1, calibration_2, d3_info
                )

                if use_physical:
                    brush_result, confidence = self.physical_mouse_fallback(
                        region_norm, confidence
                    )
                else:
                    brush_result = self.execute_brush(region_norm)

                # Step 7：深度扫描（task_types 用于自动选步长）
                scan_result = None
                selection_filter = None
                if enable_color_filter:
                    scan_result = self.deep_scan(region_norm, task_types=task_types)
                    selection_filter = self._analyze_color_distribution(scan_result)

                return {
                    'success': True,
                    'region': region_norm,
                    'method': brush_result.get('method') or brush_result.get('execution_method'),
                    'selection_filter': selection_filter,
                    'scan_result': scan_result,
                    'confidence': confidence,
                    'd3_version': d3_info.get('version') if d3_info else None,
                    'svg_selector': self._svg_selector
                }

            finally:
                self.restore_interference()

        except Exception as e:
            self.logger.error(f"Brush execution failed: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}

    def _analyze_color_distribution(self, scan_result):
        """
        颜色分布分析（v1.4：采样汇报模式）。

        设计变更：不再由脚本直接下结论。
        classifyColor 的硬编码阈值（r > 150）无法处理"浅粉色""米黄色"等模糊语义。
        改为将原始 RGB 采样值返回给 OpenClaw，由 VLM 结合用户意图实时裁定。

        返回字段：
          raw_rgb_samples      - points_sample 中的原始 rawFill 值（供 VLM 裁定）
          suggested_dominant   - 脚本初步建议（仅供参考，可被 VLM 否定）
          color_distribution   - 语义化分类统计（参考）
          vlm_instruction      - 传递给 VLM 的判定指令
          scan_method          - 扫描方法（日志用）
          total_points         - 总点数（日志用）
        """
        if not scan_result or scan_result.get('total_points', 0) == 0:
            return None

        points_sample = scan_result.get('points_sample', [])
        raw_rgb_samples = [
            {
                'rawFill': p.get('rawFill'),
                'color':   p.get('color'),   # 脚本的语义分类（仅参考）
                'tag':     p.get('tag'),
                'cx':      p.get('cx'),
                'cy':      p.get('cy'),
            }
            for p in points_sample
        ]

        return {
            # VLM 裁定所需的原始数据
            'raw_rgb_samples': raw_rgb_samples,
            'vlm_instruction': (
                "请根据以上 raw_rgb_samples 中的真实 RGB 值，结合用户描述的颜色意图，"
                "判定哪些采样点匹配目标颜色。若采样颜色与用户意图不符，"
                "请返回 requery=true 并给出新的坐标偏移方向。"
            ),
            # 脚本初步建议（供 VLM 参考，可被否定）
            'suggested_dominant':       scan_result.get('dominant_color'),
            'suggested_dominant_count': scan_result.get('dominant_color_count'),
            'color_distribution':       scan_result.get('color_distribution', {}),
            # 日志字段
            'scan_method':  scan_result.get('scan_method'),
            'total_points': scan_result.get('total_points'),
        }
