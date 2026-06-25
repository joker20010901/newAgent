"""
基础视觉技能
包含视觉框选、点击、悬停等基础操作
"""
from typing import Dict, Any, List
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.logger import logger
import time
import pyautogui
import yaml
from pathlib import Path


# 加载坐标映射配置
def _load_coordinate_config():
    """加载坐标映射配置"""
    newagent_dir = Path(__file__).parent.parent.parent.parent
    config_path = newagent_dir / "config" / "settings.yaml"
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
        svg_to_physical = config.get("coordinate", {}).get("svg_to_physical", {})
        return {
            "scale_x": svg_to_physical.get("scale_x", 1.0),
            "scale_y": svg_to_physical.get("scale_y", 1.0),
            "offset_x": svg_to_physical.get("offset_x", 0),
            "offset_y": svg_to_physical.get("offset_y", 0),
        }


COORD_CONFIG = _load_coordinate_config()


class VisionBrushSkill:
    """视觉框选技能"""

    name = "vision_brush"
    description = "基于视觉的框选操作，用于选择图表中的数据点或区域。可接受标准化坐标(0-1000)或像素坐标，会自动检测并转换。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "region": {
                "type": "array",
                "items": {"type": "number"},
                "minItems": 4,
                "maxItems": 4,
                "description": "框选区域 [x1, y1, x2, y2]，可以是标准化坐标(0-1000)或像素坐标",
            }
        },
        "required": ["region"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行视觉框选

        Args:
            browser: 浏览器管理器
            params: {"region": [x1, y1, x2, y2]}

        Returns:
            执行结果
        """
        try:
            region = params.get("region")
            if not region or len(region) != 4:
                return {"success": False, "result": None, "error": "Invalid region"}

            # 自动检测坐标类型：如果所有值都<=1000，认为是标准化坐标；否则是像素坐标
            viewport.sync_from_browser(browser)
            max_val = max(region)
            if max_val <= 1000:
                # 标准化坐标，需要转换
                region_pixel = viewport.region_norm_to_pixel(region)
                logger.info(f"Vision brush: norm{region} -> pixel{region_pixel}")
            else:
                # 像素坐标，直接使用
                region_pixel = [int(x) for x in region]
                # 转换为标准化坐标用于记录
                region_norm = viewport.region_pixel_to_norm(region_pixel)
                logger.info(f"Vision brush: pixel{region_pixel} (norm{region_norm})")

            x1, y1, x2, y2 = region_pixel

            logger.info(f"Executing brush via D3 API (JavaScript injection)")

            # 首先诊断页面结构（D3 v3兼容）
            diagnostic_script = """
            (function() {
                const svg = d3.select('svg');
                const svgNode = svg.node();
                const rect = svgNode.getBoundingClientRect();

                // 检查是否有brush
                const brushGroup = svg.select('.brush');
                const hasBrush = !brushGroup.empty();

                // 检查所有g元素（D3 v3兼容：使用[0]访问数组）
                const allGroups = [];
                svg.selectAll('g')[0].forEach(function(g) {
                    if (g.className && g.className.baseVal) {
                        allGroups.push(g.className.baseVal);
                    }
                });

                return {
                    hasBrush: hasBrush,
                    svgRect: {left: rect.left, top: rect.top, width: rect.width, height: rect.height},
                    allGroups: allGroups,
                    d3Version: d3.version || 'unknown'
                };
            })();
            """

            diagnostic = browser.page.evaluate(diagnostic_script)
            logger.info(f"Page diagnostic: {diagnostic}")

            # 方法1：尝试直接调用D3 brush API或创建brush
            brush_script = f"""
            (function() {{
                try {{
                    const svg = d3.select('svg');
                    const svgNode = svg.node();
                    const rect = svgNode.getBoundingClientRect();

                    // 屏幕坐标
                    const screenX1 = {x1};
                    const screenY1 = {y1};
                    const screenX2 = {x2};
                    const screenY2 = {y2};

                    // 转换为相对于SVG的坐标
                    const svgX1 = screenX1 - rect.left;
                    const svgY1 = screenY1 - rect.top;
                    const svgX2 = screenX2 - rect.left;
                    const svgY2 = screenY2 - rect.top;

                    console.log('Screen coords:', screenX1, screenY1, screenX2, screenY2);
                    console.log('SVG rect:', rect.left, rect.top, rect.width, rect.height);
                    console.log('SVG relative coords:', svgX1, svgY1, svgX2, svgY2);

                    // 查找或创建brush
                    let brushGroup = svg.select('.brush');

                    if (brushGroup.empty()) {{
                        console.log('No existing brush, creating new one');

                        // 检查D3版本并使用对应API
                        const d3Version = d3.version || 'unknown';
                        console.log('D3 version:', d3Version);

                        let brush;
                        if (d3.svg && d3.svg.brush) {{
                            // D3 v3
                            brush = d3.svg.brush()
                                .x(d3.scale.identity().domain([0, rect.width]))
                                .y(d3.scale.identity().domain([0, rect.height]))
                                .on('brush', function() {{
                                    console.log('Brush event (v3)');
                                }});
                        }} else if (d3.brush) {{
                            // D3 v4+
                            brush = d3.brush()
                                .extent([[0, 0], [rect.width, rect.height]])
                                .on('brush', function() {{
                                    console.log('Brush event (v4+)');
                                }});
                        }} else {{
                            return {{success: false, error: 'D3 brush not available'}};
                        }}

                        brushGroup = svg.append('g')
                            .attr('class', 'brush')
                            .call(brush);

                        // 设置brush选择区域
                        if (d3.svg && d3.svg.brush) {{
                            // D3 v3: 使用extent()
                            brush.extent([[svgX1, svgY1], [svgX2, svgY2]]);
                            brushGroup.call(brush);
                        }} else {{
                            // D3 v4+: 使用move()
                            const selection = [[svgX1, svgY1], [svgX2, svgY2]];
                            brushGroup.call(brush.move, selection);
                        }}

                        return {{
                            success: true,
                            method: 'd3_brush_created',
                            version: d3Version,
                            selection: [[svgX1, svgY1], [svgX2, svgY2]],
                            svgRect: {{left: rect.left, top: rect.top}}
                        }};
                    }} else {{
                        console.log('Found existing brush group');

                        // 使用现有brush（尝试两种版本）
                        if (d3.svg && d3.svg.brush) {{
                            const brush = d3.svg.brush()
                                .x(d3.scale.identity().domain([0, rect.width]))
                                .y(d3.scale.identity().domain([0, rect.height]));
                            brush.extent([[svgX1, svgY1], [svgX2, svgY2]]);
                            brushGroup.call(brush);
                        }} else {{
                            const brush = d3.brush()
                                .extent([[0, 0], [rect.width, rect.height]]);
                            const selection = [[svgX1, svgY1], [svgX2, svgY2]];
                            brushGroup.call(brush.move, selection);
                        }}

                        return {{
                            success: true,
                            method: 'd3_brush_existing',
                            selection: [[svgX1, svgY1], [svgX2, svgY2]],
                            svgRect: {{left: rect.left, top: rect.top}}
                        }};
                    }}

                }} catch (e) {{
                    console.error('Brush execution error:', e);
                    return {{success: false, error: e.toString(), stack: e.stack}};
                }}
            }})();
            """

            result = browser.page.evaluate(brush_script)
            logger.info(f"Brush script result: {result}")

            if result.get("success"):
                time.sleep(0.5)  # 等待UI更新
                return {
                    "success": True,
                    "result": {
                        "region_pixel": region_pixel,
                        "method": result.get("method"),
                        "details": result
                    },
                    "error": None,
                }
            else:
                # 如果JavaScript方法失败，回退到物理鼠标模拟（pyautogui）
                logger.warning(f"D3 brush API failed: {result.get('error')}, falling back to physical mouse simulation")

                # 先在页面上绘制视觉标注，显示目标区域
                try:
                    browser.page.evaluate(f"""
                        () => {{
                            // 移除旧的标注
                            const oldMarker = document.getElementById('brush-target-marker');
                            if (oldMarker) oldMarker.remove();

                            // 创建标注框
                            const marker = document.createElement('div');
                            marker.id = 'brush-target-marker';
                            marker.style.cssText = `
                                position: fixed;
                                left: {x1}px;
                                top: {y1}px;
                                width: {x2 - x1}px;
                                height: {y2 - y1}px;
                                border: 3px solid #00ff00;
                                background: rgba(0, 255, 0, 0.1);
                                z-index: 999998;
                                pointer-events: none;
                                box-shadow: 0 0 10px rgba(0, 255, 0, 0.5);
                            `;

                            // 添加标签
                            const label = document.createElement('div');
                            label.textContent = '目标区域';
                            label.style.cssText = `
                                position: absolute;
                                top: -25px;
                                left: 0;
                                background: rgba(0, 255, 0, 0.9);
                                color: black;
                                padding: 2px 8px;
                                font-size: 12px;
                                font-weight: bold;
                                border-radius: 3px;
                            `;
                            marker.appendChild(label);

                            document.body.appendChild(marker);

                            // 3秒后自动移除
                            setTimeout(() => {{
                                if (marker.parentNode) {{
                                    marker.remove();
                                }}
                            }}, 3000);
                        }}
                    """)
                    logger.info(f"Visual marker drawn at browser coords: ({x1}, {y1}) to ({x2}, {y2})")
                    time.sleep(1)  # 等待1秒让用户看到标注
                except Exception as e:
                    logger.warning(f"Failed to draw visual marker: {e}")

                # 获取浏览器窗口位置（需要转换为屏幕绝对坐标）
                try:
                    # 获取浏览器窗口的屏幕位置
                    window_position = browser.page.evaluate("""
                        () => {
                            return {
                                screenX: window.screenX || window.screenLeft || 0,
                                screenY: window.screenY || window.screenTop || 0,
                                outerWidth: window.outerWidth,
                                outerHeight: window.outerHeight,
                                innerWidth: window.innerWidth,
                                innerHeight: window.innerHeight
                            };
                        }
                    """)

                    # 计算浏览器内容区域的偏移（工具栏、地址栏等）
                    chrome_offset_x = window_position.get('screenX', 0)
                    chrome_offset_y = window_position.get('screenY', 0)

                    # 计算标题栏和工具栏的高度
                    outer_height = window_position.get('outerHeight', 0)
                    inner_height = window_position.get('innerHeight', 0)
                    toolbar_height = outer_height - inner_height

                    # 应用坐标映射配置（SCALE 和 OFFSET）
                    # 公式: screen_coord = (browser_coord * SCALE) + OFFSET + window_position
                    screen_x1 = (x1 * COORD_CONFIG['scale_x']) + COORD_CONFIG['offset_x'] + chrome_offset_x
                    screen_y1 = (y1 * COORD_CONFIG['scale_y']) + COORD_CONFIG['offset_y'] + chrome_offset_y
                    screen_x2 = (x2 * COORD_CONFIG['scale_x']) + COORD_CONFIG['offset_x'] + chrome_offset_x
                    screen_y2 = (y2 * COORD_CONFIG['scale_y']) + COORD_CONFIG['offset_y'] + chrome_offset_y

                    logger.info(f"Browser window position: screenX={chrome_offset_x}, screenY={chrome_offset_y}, toolbar_height={toolbar_height}")
                    logger.info(f"Coordinate mapping: scale=({COORD_CONFIG['scale_x']}, {COORD_CONFIG['scale_y']}), offset=({COORD_CONFIG['offset_x']}, {COORD_CONFIG['offset_y']})")
                    logger.info(f"Converting browser coords ({x1}, {y1}) to screen coords ({screen_x1}, {screen_y1})")

                except Exception as e:
                    logger.warning(f"Failed to get window position: {e}, using browser coords directly")
                    screen_x1, screen_y1 = x1, y1
                    screen_x2, screen_y2 = x2, y2

                # 使用 Playwright 原生鼠标在页面坐标系内拖拽，避免 pyautogui 的屏幕坐标和 fail-safe 问题
                logger.info(f"Using Playwright mouse drag fallback from ({x1}, {y1}) to ({x2}, {y2})")

                browser.page.mouse.move(x1, y1)
                time.sleep(0.1)
                browser.page.mouse.down()
                time.sleep(0.1)
                browser.page.mouse.move(x2, y2, steps=12)
                time.sleep(0.1)
                browser.page.mouse.up()
                time.sleep(0.5)

                logger.info("Playwright mouse drag fallback completed")

                return {
                    "success": True,
                    "result": {"region_pixel": region_pixel, "method": "playwright_mouse_drag"},
                    "error": None,
                }

        except Exception as e:
            logger.error(f"Vision brush failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


class ClickSkill:
    """点击技能"""

    name = "click"
    description = "点击指定坐标位置。使用标准化坐标(0-1000)。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "x": {"type": "number", "description": "x坐标(0-1000)"},
            "y": {"type": "number", "description": "y坐标(0-1000)"},
        },
        "required": ["x", "y"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行点击

        Args:
            browser: 浏览器管理器
            params: {"x": float, "y": float}

        Returns:
            执行结果
        """
        try:
            x_norm = params.get("x")
            y_norm = params.get("y")

            if x_norm is None or y_norm is None:
                return {"success": False, "result": None, "error": "Missing x or y"}

            viewport.sync_from_browser(browser)

            # 转换为像素坐标
            x_pixel, y_pixel = viewport.norm_to_pixel(x_norm, y_norm)

            logger.info(f"Click: norm({x_norm}, {y_norm}) -> pixel({x_pixel}, {y_pixel})")

            # 执行点击
            browser.click(x_pixel, y_pixel)

            time.sleep(0.3)  # 等待UI响应

            return {
                "success": True,
                "result": {"x_pixel": x_pixel, "y_pixel": y_pixel},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Click failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


class HoverSkill:
    """悬停技能"""

    name = "hover"
    description = "将鼠标悬停在指定坐标位置，用于触发tooltip或高亮效果。使用标准化坐标(0-1000)。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "x": {"type": "number", "description": "x坐标(0-1000)"},
            "y": {"type": "number", "description": "y坐标(0-1000)"},
            "duration": {
                "type": "number",
                "description": "悬停时长(毫秒)",
                "default": 500,
            },
        },
        "required": ["x", "y"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行悬停

        Args:
            browser: 浏览器管理器
            params: {"x": float, "y": float, "duration": int}

        Returns:
            执行结果
        """
        try:
            x_norm = params.get("x")
            y_norm = params.get("y")
            duration = params.get("duration", 500)

            if x_norm is None or y_norm is None:
                return {"success": False, "result": None, "error": "Missing x or y"}

            viewport.sync_from_browser(browser)

            # 转换为像素坐标
            x_pixel, y_pixel = viewport.norm_to_pixel(x_norm, y_norm)

            logger.info(f"Hover: norm({x_norm}, {y_norm}) -> pixel({x_pixel}, {y_pixel})")

            # 执行悬停
            browser.hover(x_pixel, y_pixel)
            browser.wait(duration)

            return {
                "success": True,
                "result": {"x_pixel": x_pixel, "y_pixel": y_pixel},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Hover failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出技能实例
vision_brush = VisionBrushSkill()
click = ClickSkill()
hover = HoverSkill()
