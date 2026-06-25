"""
带 DOM 提示的视觉定位技能
结合 DOM 信息和视觉理解来决定框选位置
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.chart_utils import select_main_svg
from newAgent.src.core.hybrid_probe import HybridProbe
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.utils.logger import logger
from collections import defaultdict


class VisionLocateWithHintSkill:
    """带提示的视觉定位 - 结合 DOM 信息和视觉理解"""

    name = "vision_locate_with_hint"
    description = "带提示的视觉定位：先用 DOM 探针分析页面结构（颜色分布、元素类型等），然后将这些信息作为提示提供给 VLM，让 VLM 结合视觉理解和 DOM 提示来决定框选位置。适合需要结合结构信息的任务。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "task_description": {
                "type": "string",
                "description": "任务描述（如'找到红色点最密集的区域'）",
            },
        },
        "required": ["task_description"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行带提示的视觉定位

        Args:
            browser: 浏览器管理器
            params: {"task_description": str}

        Returns:
            执行结果，包含 VLM 决定的框选范围
        """
        try:
            task_description = params.get("task_description", "")

            if not task_description:
                return {"success": False, "result": None, "error": "Missing task_description"}

            logger.info(f"Vision locate with hint: task='{task_description}'")

            # 1. 使用 DOM 探针获取页面信息
            probe = HybridProbe(browser)
            dom_data = probe.get_data()

            elements = dom_data.get("visualization", {}).get("svg_elements", [])
            if not elements:
                return {"success": False, "result": None, "error": "No SVG elements found"}

            viewport.sync_from_browser(browser)
            main_svg = select_main_svg(elements)
            if not main_svg:
                return {"success": False, "result": None, "error": "Cannot select main SVG"}

            svg_bbox = main_svg.get("bbox", {})
            logger.info(f"SVG bbox: {svg_bbox}")

            # 2. 分析颜色分布
            color_groups = defaultdict(int)
            for svg in elements:
                for key, count in svg.get("children", {}).items():
                    if count:
                        color_groups[key] += count

            color_info = "\n".join([f"  - {color}: {count} 个元素" for color, count in sorted(color_groups.items(), key=lambda x: -x[1])[:5]])
            logger.info(f"Color distribution:\n{color_info}")

            # 3. 分析元素类型分布
            type_groups = defaultdict(int)
            for svg in elements:
                for el_type, count in svg.get("children", {}).items():
                    if count:
                        type_groups[el_type] += count

            type_info = "\n".join([f"  - {el_type}: {count} 个" for el_type, count in sorted(type_groups.items(), key=lambda x: -x[1])])
            logger.info(f"Element types:\n{type_info}")

            # 4. 截取页面
            screenshot_path = browser.screenshot()
            logger.info(f"Screenshot saved: {screenshot_path}")

            # 5. 获取页面尺寸
            page_size = browser.page.evaluate("""
                () => {
                    return {
                        width: window.innerWidth,
                        height: window.innerHeight
                    };
                }
            """)
            page_width = page_size.get("width", 1920)
            page_height = page_size.get("height", 1080)

            # 6. 构建 VLM 提示词（包含 DOM 信息）
            prompt = f"""
你正在分析一个可视化页面。我已经用 DOM 探针分析了页面结构，以下是一些辅助信息：

**页面尺寸**：{page_width}px × {page_height}px

**SVG 可视化区域**：
- 位置：({svg_bbox.get('x', 0):.0f}, {svg_bbox.get('y', 0):.0f})
- 尺寸：{svg_bbox.get('width', 600):.0f}px × {svg_bbox.get('height', 600):.0f}px

**颜色分布**（DOM 探针检测到的）：
{color_info}

**元素类型分布**：
{type_info}

**任务**：{task_description}

**要求**：
1. 结合上述 DOM 信息和你的视觉理解
2. 确定应该框选的具体区域
3. 返回框选区域的绝对坐标（像素坐标）

**输出格式**（JSON）：
{{
    "understanding": "对页面的理解（结合 DOM 信息和视觉观察）",
    "analysis": "目标区域的分析（为什么选择这个区域，如何结合 DOM 信息）",
    "target_region": {{
        "x1": 100,  // 左上角 x 坐标（像素）
        "y1": 200,  // 左上角 y 坐标（像素）
        "x2": 300,  // 右下角 x 坐标（像素）
        "y2": 400   // 右下角 y 坐标（像素）
    }},
    "confidence": 0.95
}}

注意：
- 坐标必须在页面范围内（0 <= x <= {page_width}, 0 <= y <= {page_height}）
- DOM 信息只是辅助，最终决策基于你的视觉理解
"""

            # 7. 调用 VLM
            vlm = VLMClient()
            response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )
            logger.info(f"VLM response: {response}")

            # 8. 解析 VLM 返回的坐标
            target_region = response.get("target_region", {})
            x1 = target_region.get("x1", 0)
            y1 = target_region.get("y1", 0)
            x2 = target_region.get("x2", page_width)
            y2 = target_region.get("y2", page_height)

            # 确保坐标在有效范围内
            x1 = max(0, min(x1, page_width))
            y1 = max(0, min(y1, page_height))
            x2 = max(0, min(x2, page_width))
            y2 = max(0, min(y2, page_height))

            logger.info(f"Target bbox (pixel): [{x1}, {y1}, {x2}, {y2}]")

            # 9. 转换为标准化坐标
            region_norm = viewport.region_pixel_to_norm([int(x1), int(y1), int(x2), int(y2)])
            logger.info(f"Normalized coords: {region_norm}")

            return {
                "success": True,
                "result": {
                    "region": region_norm,
                    "region_pixel": [int(x1), int(y1), int(x2), int(y2)],
                    "understanding": response.get("understanding", ""),
                    "analysis": response.get("analysis", ""),
                    "confidence": response.get("confidence", 0.5),
                    "dom_hints": {
                        "colors": dict(color_groups),
                        "element_types": dict(type_groups)
                    }
                },
                "error": None
            }

        except Exception as e:
            logger.error(f"Vision locate with hint failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
vision_locate_with_hint = VisionLocateWithHintSkill()