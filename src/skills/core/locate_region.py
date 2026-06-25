"""
子图边界定位技能
用 DOM 定位子图边界，返回整个子图的坐标范围
"""
from typing import Dict, Any, List, Tuple
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.chart_utils import infer_grid_size_from_elements, select_main_svg
from newAgent.src.core.probe_selector import ProbeSelector
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.logger import logger
import re
from collections import defaultdict


class LocateRegionSkill:
    """子图边界定位 - 返回子图的完整边界"""

    name = "locate_region"
    description = "子图边界定位：用 DOM 定位子图的边界坐标（如'第2行第1列'），返回整个子图的范围。注意：此技能只返回子图边界，不做具体区域分析。如需在子图内精确定位，请使用 vision_locate_subgraph。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "target_description": {
                "type": "string",
                "description": "目标区域的描述（如'点最密集的区域'、'第3行第4列的子图'等）",
            },
        },
        "required": ["target_description"],
    }

    @staticmethod
    def _extract_color_from_description(description: str, available_colors: List[str]) -> str:
        """从描述中提取颜色，匹配实际存在的颜色

        Args:
            description: 描述文本
            available_colors: 页面中实际存在的颜色列表

        Returns:
            匹配到的颜色值，或None
        """
        # 中文颜色关键词
        color_keywords = {
            '红': ['red', 'rgb(255', 'rgb(128, 0, 0)', '#ff0000', '#f00'],
            '绿': ['green', 'rgb(0, 255', 'rgb(0, 128, 0)', '#00ff00', '#0f0'],
            '蓝': ['blue', 'rgb(0, 0, 255)', 'rgb(0, 0, 128)', '#0000ff', '#00f'],
            '黄': ['yellow', 'rgb(255, 255, 0)', '#ffff00', '#ff0'],
            '紫': ['purple', 'rgb(128, 0, 128)', '#800080'],
            '橙': ['orange', 'rgb(255, 165, 0)', '#ffa500'],
        }

        # 检查描述中是否包含颜色关键词
        for cn_color, patterns in color_keywords.items():
            if cn_color in description:
                # 在实际颜色中查找匹配
                for color in available_colors:
                    for pattern in patterns:
                        if pattern.lower() in color.lower():
                            return color

        return None

    @staticmethod
    def _is_visualization_element(element: Dict[str, Any]) -> bool:
        fill = str(element.get("fill", "")).strip().lower()
        stroke = str(element.get("stroke", "")).strip().lower()
        bbox = element.get("bbox") or {}
        width = float(bbox.get("width", 0) or 0)
        height = float(bbox.get("height", 0) or 0)
        return fill not in {"", "none"} or stroke not in {"", "none"} or (width > 0 and height > 0)

    @staticmethod
    def discover_element_types(elements: List[Dict[str, Any]]) -> Dict[str, int]:
        counts: Dict[str, int] = defaultdict(int)
        for element in elements:
            element_type = element.get("type") or element.get("tag") or "unknown"
            counts[str(element_type)] += 1
        return dict(counts)

    @staticmethod
    def extract_color_palette(elements: List[Dict[str, Any]]) -> Dict[str, int]:
        palette: Dict[str, int] = defaultdict(int)
        for element in elements:
            color = str(element.get("fill", "")).strip().lower()
            if color and color != "none":
                palette[color] += 1
        return dict(palette)

    @staticmethod
    def _get_element_center(element: Dict) -> Tuple[float, float]:
        """获取元素中心坐标"""
        if "bbox" in element:
            bbox = element["bbox"]
            cx = bbox.get("x", 0) + bbox.get("width", 0) / 2
            cy = bbox.get("y", 0) + bbox.get("height", 0) / 2
            return cx, cy
        return 0, 0

    @staticmethod
    def _calculate_bounding_box(elements: List[Dict], margin_ratio: float = 0.15) -> Dict:
        """计算元素的最小包围盒

        Args:
            elements: 元素列表
            margin_ratio: 边距比例（默认15%）

        Returns:
            边界框 {x1, y1, x2, y2}
        """
        if not elements:
            return None

        points = []
        for el in elements:
            cx, cy = LocateRegionSkill._get_element_center(el)
            if cx > 0 and cy > 0:  # 过滤无效坐标
                points.append((cx, cy))

        if not points:
            return None

        xs = [p[0] for p in points]
        ys = [p[1] for p in points]

        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        # 添加边距
        width = max_x - min_x
        height = max_y - min_y
        margin_x = width * margin_ratio if width > 0 else 10
        margin_y = height * margin_ratio if height > 0 else 10

        return {
            'x1': min_x - margin_x,
            'y1': min_y - margin_y,
            'x2': max_x + margin_x,
            'y2': max_y + margin_y
        }

    @staticmethod
    def _infer_grid_size(target_description: str, page_elements: List[Dict], svg_bbox: Dict) -> int:
        """推断子图网格大小，优先使用页面元素分布。"""
        explicit_size = re.search(r'(\d+)x(\d+)', target_description)
        if explicit_size and explicit_size.group(1) == explicit_size.group(2):
            return max(2, int(explicit_size.group(1)))

        if page_elements:
            inferred = infer_grid_size_from_elements(page_elements, svg_bbox)
            if inferred:
                return inferred

        return 4


    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行区域定位 - 只返回子图边界，不计算具体元素位置

        Args:
            browser: 浏览器管理器
            params: {"target_description": str}

        Returns:
            执行结果，包含子图边界坐标
        """
        try:
            target_description = params.get("target_description", "")

            if not target_description:
                return {"success": False, "result": None, "error": "Missing target_description"}

            logger.info(f"Locate region: description='{target_description}'")

            # 1. 智能选择探针获取可视化信息
            task_context = f"定位区域: {target_description}"
            probe = ProbeSelector.select_probe(browser, task_context)

            # 获取可视化信息
            page_elements = []
            if hasattr(probe, 'get_visualization_info'):
                # HybridProbe
                viz_info = probe.get_visualization_info()
                svg_elements = viz_info.get("svg_elements", [])
            else:
                # 完整 DOM Probe
                probe.inject_d3_probe()
                dom_data = probe.get_data()
                page_elements = [
                    el for el in dom_data.get("elements", [])
                    if el.get("type") not in {"svg", "g"}
                ]
                svg_elements = [{"bbox": el.get("bbox", {})} for el in dom_data.get("elements", []) if el.get("type") == "svg"]

            if not svg_elements:
                return {"success": False, "result": None, "error": "No SVG elements found"}

            viewport.sync_from_browser(browser)
            main_svg = select_main_svg(svg_elements)
            if not main_svg:
                return {"success": False, "result": None, "error": "Cannot select main SVG"}

            svg_bbox = main_svg["bbox"]
            logger.info(f"SVG bbox: {svg_bbox}")

            # 2. 解析目标描述，提取子图位置
            row_match = re.search(r'第(\d+)行', target_description)
            col_match = re.search(r'第(\d+)列', target_description)

            # 如果指定了子图位置，返回该子图的边界
            if row_match and col_match:
                row = int(row_match.group(1)) - 1
                col = int(col_match.group(1)) - 1
                logger.info(f"Target subgraph: row={row}, col={col}")

                # 计算子图边界
                svg_x = svg_bbox.get("x", 0)
                svg_y = svg_bbox.get("y", 0)
                svg_w = svg_bbox.get("width", 600)
                svg_h = svg_bbox.get("height", 600)

                matrix_size = LocateRegionSkill._infer_grid_size(target_description, page_elements, svg_bbox)
                logger.info(f"Inferred subgraph grid size: {matrix_size}x{matrix_size}")
                cell_w = svg_w / matrix_size
                cell_h = svg_h / matrix_size

                x1 = svg_x + col * cell_w
                y1 = svg_y + row * cell_h
                x2 = x1 + cell_w
                y2 = y1 + cell_h

                logger.info(f"Subgraph bbox (pixel): [{x1:.1f}, {y1:.1f}, {x2:.1f}, {y2:.1f}]")

                # 转换为标准化坐标
                region_norm = viewport.region_pixel_to_norm([int(x1), int(y1), int(x2), int(y2)])
                logger.info(f"Normalized coords: {region_norm}")

                return {
                    "success": True,
                    "result": {
                        "region": region_norm,
                        "region_pixel": [int(x1), int(y1), int(x2), int(y2)],
                        "subgraph_position": f"row={row}, col={col}",
                        "description": target_description
                    },
                    "error": None
                }
            else:
                # 如果没有指定子图位置，返回整个SVG的边界
                svg_x1 = svg_bbox.get("x", 0)
                svg_y1 = svg_bbox.get("y", 0)
                svg_x2 = svg_x1 + svg_bbox.get("width", 600)
                svg_y2 = svg_y1 + svg_bbox.get("height", 600)

                logger.info(f"Full SVG bbox (pixel): [{svg_x1:.1f}, {svg_y1:.1f}, {svg_x2:.1f}, {svg_y2:.1f}]")

                region_norm = viewport.region_pixel_to_norm([int(svg_x1), int(svg_y1), int(svg_x2), int(svg_y2)])
                logger.info(f"Normalized coords: {region_norm}")

                return {
                    "success": True,
                    "result": {
                        "region": region_norm,
                        "region_pixel": [int(svg_x1), int(svg_y1), int(svg_x2), int(svg_y2)],
                        "subgraph_position": "full",
                        "description": target_description
                    },
                    "error": None
                }

        except Exception as e:
            logger.error(f"Locate region failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
locate_region = LocateRegionSkill()