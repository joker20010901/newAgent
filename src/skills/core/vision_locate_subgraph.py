"""
子图内视觉定位技能
先用 DOM 定位子图边界，然后让 VLM 分析子图并决定框选位置
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.chart_utils import infer_grid_size_from_elements, select_main_svg
from newAgent.src.core.probe_selector import ProbeSelector
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.utils.logger import logger
import re


class VisionLocateSubgraphSkill:
    """子图内视觉定位 - 在特定子图内让 VLM 决定框选位置"""

    name = "vision_locate_subgraph"
    description = "【推荐】子图内视觉定位：先用 DOM 定位到指定子图（如'第2行第1列'），然后让 VLM 分析该子图的截图，基于视觉理解决定具体框选位置。适合'在某个子图中找到最密集/特定区域'的任务。VLM 会智能决定最终坐标，不依赖代码计算。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "subgraph_description": {
                "type": "string",
                "description": "子图位置描述（如'第2行第1列的子图'）",
            },
            "task_description": {
                "type": "string",
                "description": "在子图内的任务描述（如'找到红色点最密集的区域'）",
            },
        },
        "required": ["subgraph_description", "task_description"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行子图内视觉定位

        Args:
            browser: 浏览器管理器
            params: {
                "subgraph_description": str,
                "task_description": str
            }

        Returns:
            执行结果，包含 VLM 决定的框选范围
        """
        try:
            subgraph_description = params.get("subgraph_description", "")
            task_description = params.get("task_description", "")

            if not subgraph_description or not task_description:
                return {"success": False, "result": None, "error": "Missing required parameters"}

            logger.info(f"Vision locate subgraph: subgraph='{subgraph_description}', task='{task_description}'")

            # 1. 提取任务中提到的颜色
            color_keywords = {
                "红色": "red (鲜艳的红色或橙红色)",
                "绿色": "green (明显的绿色)",
                "蓝色": "blue (蓝色或深蓝色)",
                "黄色": "yellow (黄色或金黄色)",
                "橙色": "orange (橙色)",
                "紫色": "purple (紫色或紫红色)",
                "灰色": "gray (灰色)",
                "黑色": "black (黑色)",
                "白色": "white (白色)",
            }

            target_colors = []
            for cn_color, en_desc in color_keywords.items():
                if cn_color in task_description:
                    target_colors.append((cn_color, en_desc))

            # 构建颜色识别提示
            color_hint = ""
            if target_colors:
                color_list = ", ".join([f"{cn}({en})" for cn, en in target_colors])
                color_hint = f"\n**目标颜色**：{color_list}\n- 请特别注意准确识别这些颜色，不要与其他颜色混淆\n"
                logger.info(f"Target colors extracted: {[cn for cn, _ in target_colors]}")

            # 2. 智能选择探针定位子图边界
            task_context = f"定位子图边界: {subgraph_description}"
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

            # 2. 解析子图位置
            row_match = re.search(r'第(\d+)行', subgraph_description)
            col_match = re.search(r'第(\d+)列', subgraph_description)

            if not row_match or not col_match:
                return {"success": False, "result": None, "error": "Cannot parse subgraph position"}

            row = int(row_match.group(1)) - 1
            col = int(col_match.group(1)) - 1
            logger.info(f"Target subgraph: row={row}, col={col}")

            # 3. 计算子图边界
            svg_x = svg_bbox.get("x", 0)
            svg_y = svg_bbox.get("y", 0)
            svg_w = svg_bbox.get("width", 600)
            svg_h = svg_bbox.get("height", 600)

            matrix_size = infer_grid_size_from_elements(page_elements, svg_bbox) if page_elements else 4
            logger.info(f"Inferred subgraph grid size: {matrix_size}x{matrix_size}")
            cell_w = svg_w / matrix_size
            cell_h = svg_h / matrix_size

            subgraph_x1 = svg_x + col * cell_w
            subgraph_y1 = svg_y + row * cell_h
            subgraph_x2 = subgraph_x1 + cell_w
            subgraph_y2 = subgraph_y1 + cell_h

            logger.info(f"Subgraph bbox (pixel): [{subgraph_x1:.1f}, {subgraph_y1:.1f}, {subgraph_x2:.1f}, {subgraph_y2:.1f}]")

            # 4. 截取整个页面（VLM 会看到整个页面，但我们会告诉它关注哪个区域）
            screenshot_path = browser.screenshot()
            logger.info(f"Screenshot saved: {screenshot_path}")

            # 5. 构建 VLM 提示词
            # 计算示例坐标（子图中心区域的一个小框）
            example_x1 = int(subgraph_x1 + cell_w * 0.2)
            example_y1 = int(subgraph_y1 + cell_h * 0.2)
            example_x2 = int(subgraph_x1 + cell_w * 0.6)
            example_y2 = int(subgraph_y1 + cell_h * 0.6)

            prompt = f"""
你正在分析一个可视化页面中的特定子图。

**子图位置**：{subgraph_description}
**子图边界（像素坐标）**：
- 左上角：({subgraph_x1:.1f}, {subgraph_y1:.1f})
- 右下角：({subgraph_x2:.1f}, {subgraph_y2:.1f})
- 宽度：{cell_w:.1f}px
- 高度：{cell_h:.1f}px

**任务**：{task_description}
{color_hint}
**分析步骤**：
1. **识别子图中的颜色**：
   - 仔细区分子图中的所有颜色
   - 不要混淆相似颜色
2. **分析目标颜色的分布**：观察目标颜色数据点在子图内的分布和密度
3. **确定框选区域**：找到目标颜色最密集的区域

**要求**：
1. 重点关注上述子图区域
2. 在这个子图内分析数据分布
3. 确定应该框选的具体区域（必须完全在子图范围内）
4. 返回框选区域的绝对坐标（像素坐标，保留1位小数）

**坐标约束（严格遵守）**：
- x1 必须 >= {subgraph_x1:.1f} 且 < x2
- y1 必须 >= {subgraph_y1:.1f} 且 < y2
- x2 必须 <= {subgraph_x2:.1f} 且 > x1
- y2 必须 <= {subgraph_y2:.1f} 且 > y1

**输出格式**（JSON）：
{{
    "understanding": "对子图的理解（包括颜色编码）",
    "analysis": "目标区域的分析（说明如何识别目标颜色，为什么选择这个区域）",
    "target_region": {{
        "x1": {example_x1},  // 示例：左上角 x 坐标
        "y1": {example_y1},  // 示例：左上角 y 坐标
        "x2": {example_x2},  // 示例：右下角 x 坐标
        "y2": {example_y2}   // 示例：右下角 y 坐标
    }},
    "confidence": 0.95
}}

注意：
- 框选区域必须完全在子图范围内，不能超出边界
- 不要框选整个子图，要精确定位到目标区域
- 坐标值必须在上述约束范围内
- 务必准确识别颜色，避免混淆
"""

            # 6. 调用 VLM
            vlm = VLMClient()
            response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )
            logger.info(f"VLM response: {response}")

            # 7. 解析 VLM 返回的坐标
            target_region = response.get("target_region", {})
            x1_raw = target_region.get("x1", subgraph_x1)
            y1_raw = target_region.get("y1", subgraph_y1)
            x2_raw = target_region.get("x2", subgraph_x2)
            y2_raw = target_region.get("y2", subgraph_y2)

            logger.info(f"VLM raw coords: [{x1_raw}, {y1_raw}, {x2_raw}, {y2_raw}]")

            # 确保坐标严格在子图范围内
            x1 = max(subgraph_x1, min(x1_raw, subgraph_x2))
            y1 = max(subgraph_y1, min(y1_raw, subgraph_y2))
            x2 = max(subgraph_x1, min(x2_raw, subgraph_x2))
            y2 = max(subgraph_y1, min(y2_raw, subgraph_y2))

            # 检查是否有坐标被约束
            if x1 != x1_raw or y1 != y1_raw or x2 != x2_raw or y2 != y2_raw:
                logger.warning(f"Coordinates constrained: [{x1_raw}, {y1_raw}, {x2_raw}, {y2_raw}] -> [{x1:.1f}, {y1:.1f}, {x2:.1f}, {y2:.1f}]")

            logger.info(f"Target bbox (pixel): [{x1:.1f}, {y1:.1f}, {x2:.1f}, {y2:.1f}]")

            # 8. 转换为标准化坐标
            region_norm = viewport.region_pixel_to_norm([int(x1), int(y1), int(x2), int(y2)])
            logger.info(f"Normalized coords: {region_norm}")

            return {
                "success": True,
                "result": {
                    "region": region_norm,
                    "region_pixel": [int(x1), int(y1), int(x2), int(y2)],
                    "subgraph_bbox": [int(subgraph_x1), int(subgraph_y1), int(subgraph_x2), int(subgraph_y2)],
                    "understanding": response.get("understanding", ""),
                    "analysis": response.get("analysis", ""),
                    "confidence": response.get("confidence", 0.5)
                },
                "error": None
            }

        except Exception as e:
            logger.error(f"Vision locate subgraph failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
vision_locate_subgraph = VisionLocateSubgraphSkill()