"""
智能刷选技能
基于DOM数据计算最佳刷选区域
"""
from typing import Dict, Any, List, Optional, Tuple
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.probe import Probe
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.logger import logger
import time


class SmartBrushSkill:
    """智能刷选技能 - 基于DOM数据自动计算刷选区域"""

    name = "smart_brush"
    description = "智能刷选技能，通过分析DOM数据自动识别目标图元的密集区域并执行精确刷选。支持按颜色或标记类型过滤。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "target_color": {
                "type": "string",
                "description": "目标颜色（可选，如 'red', 'blue', '#ff0000'）",
                "default": None,
            },
            "mark_type": {
                "type": "string",
                "description": "目标图元类型（可选，如 'circle', 'rect', 'path'）",
                "default": None,
            },
            "density_threshold": {
                "type": "number",
                "description": "密度阈值（0-1），用于筛选密集区域",
                "default": 0.3,
            },
        },
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行智能刷选

        Args:
            browser: 浏览器管理器
            params: {"target_color": str | None, "mark_type": str | None, "density_threshold": float}

        Returns:
            执行结果
        """
        try:
            target_color = params.get("target_color")
            if isinstance(target_color, str):
                target_color = target_color.strip().lower() or None

            mark_type = params.get("mark_type")
            if isinstance(mark_type, str):
                mark_type = mark_type.strip().lower() or None

            density_threshold = params.get("density_threshold", 0.3)

            logger.info(
                f"Smart brush: target_color={target_color}, mark_type={mark_type}, threshold={density_threshold}"
            )

            probe = Probe(browser)
            probe.inject_d3_probe()
            data = probe.get_data()
            viewport.sync_from_browser(browser)

            elements = [
                el for el in data.get("elements", [])
                if el.get("type") not in {"svg", "g"} and el.get("bbox")
            ]

            if mark_type:
                elements = [el for el in elements if el.get("type") == mark_type]

            if target_color:
                elements = [el for el in elements if SmartBrushSkill._matches_color(el, target_color)]

            if not elements:
                filters = []
                if mark_type:
                    filters.append(f"mark_type={mark_type}")
                if target_color:
                    filters.append(f"target_color={target_color}")
                filter_text = ", ".join(filters) if filters else "without filters"
                return {
                    "success": False,
                    "result": None,
                    "error": f"No brushable elements found {filter_text}",
                }

            logger.info(f"Found {len(elements)} candidate elements for smart brush")

            region = SmartBrushSkill._find_densest_region(elements, density_threshold)
            if not region:
                return {
                    "success": False,
                    "result": None,
                    "error": "Could not find dense region",
                }

            x1, y1, x2, y2 = region
            logger.info(f"Densest region (screen coords): [{x1}, {y1}, {x2}, {y2}]")

            region_norm = viewport.region_pixel_to_norm([x1, y1, x2, y2])
            logger.info(f"Normalized region: {region_norm}")

            browser.page.mouse.move(x1, y1)
            time.sleep(0.2)
            browser.page.mouse.down()
            time.sleep(0.1)

            steps = 10
            for i in range(1, steps + 1):
                x = x1 + (x2 - x1) * i / steps
                y = y1 + (y2 - y1) * i / steps
                browser.page.mouse.move(x, y)
                time.sleep(0.05)

            browser.page.mouse.up()
            time.sleep(0.5)

            return {
                "success": True,
                "result": {
                    "region_pixel": [x1, y1, x2, y2],
                    "region_norm": region_norm,
                    "target_points": len(elements),
                    "total_points": len(data.get("elements", [])),
                    "mark_type": mark_type,
                    "target_color": target_color,
                },
                "error": None,
            }

        except Exception as e:
            logger.error(f"Smart brush failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}

    @staticmethod
    def _matches_color(element: Dict[str, Any], target_color: str) -> bool:
        for key in ("fill", "stroke"):
            value = element.get(key)
            if isinstance(value, str) and target_color in value.lower():
                return True
        return False

    @staticmethod
    def _find_densest_region(elements: List[Dict], threshold: float) -> Optional[Tuple[float, float, float, float]]:
        """找到最密集的区域

        Args:
            elements: 图元列表
            threshold: 密度阈值

        Returns:
            (x1, y1, x2, y2) 屏幕坐标
        """
        if not elements:
            return None

        points = []
        for element in elements:
            bbox = element.get("bbox", {})
            width = float(bbox.get("width", 0) or 0)
            height = float(bbox.get("height", 0) or 0)
            x = float(bbox.get("x", 0) or 0)
            y = float(bbox.get("y", 0) or 0)
            if width <= 0 and height <= 0:
                continue
            points.append((x + width / 2, y + height / 2, max(width, 8.0), max(height, 8.0)))

        if not points:
            return None

        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        width = max(max_x - min_x, 24.0)
        height = max(max_y - min_y, 24.0)
        shrink = min(max(threshold, 0.1), 0.8) * 0.5

        x1 = min_x + width * shrink
        y1 = min_y + height * shrink
        x2 = max_x - width * shrink
        y2 = max_y - height * shrink

        if x2 <= x1:
            center_x = (min_x + max_x) / 2
            half_w = max(width * 0.15, 12.0)
            x1, x2 = center_x - half_w, center_x + half_w
        if y2 <= y1:
            center_y = (min_y + max_y) / 2
            half_h = max(height * 0.15, 12.0)
            y1, y2 = center_y - half_h, center_y + half_h

        return (x1, y1, x2, y2)


smart_brush = SmartBrushSkill()
