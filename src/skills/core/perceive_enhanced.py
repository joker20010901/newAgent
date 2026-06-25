"""
增强感知技能
VLM视觉理解 + DOM坐标辅助
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.chart_utils import select_main_svg
from newAgent.src.core.probe import Probe
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.utils.logger import logger


class PerceiveWithCoordsSkill:
    """增强感知技能 - VLM视觉理解 + DOM坐标辅助"""

    name = "perceive_with_coords"
    description = "使用VLM分析截图，同时提供DOM坐标数据作为参考。VLM会综合视觉和坐标信息进行分析，适用于需要精确定位的任务（如刷选特定颜色的密集区域）。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "task_description": {
                "type": "string",
                "description": "任务描述（如'找到红色点最密集的区域'）",
            },
            "return_coords": {
                "type": "boolean",
                "description": "是否返回坐标（如果任务需要操作，设为true）",
                "default": True,
            },
        },
        "required": ["task_description"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行增强感知

        Args:
            browser: 浏览器管理器
            params: {"task_description": str, "return_coords": bool}

        Returns:
            执行结果，包含VLM的分析和坐标（如果需要）
        """
        try:
            task_description = params.get("task_description", "")
            return_coords = params.get("return_coords", True)

            if not task_description:
                return {"success": False, "result": None, "error": "Missing task_description"}

            logger.info(f"Perceive with coords: task='{task_description}'")

            # 1. 截图
            screenshot_path = browser.screenshot()
            logger.info(f"Screenshot saved: {screenshot_path}")

            # 2. 获取DOM坐标数据
            probe = Probe(browser)
            probe.inject_d3_probe()
            dom_data = probe.get_data()

            # 提取有用的坐标信息
            elements = dom_data.get("elements", [])

            # 获取SVG的bbox信息（用于坐标转换）
            svg_elements = [el for el in elements if el.get("type") == "svg"]
            svg_bbox = None
            if svg_elements:
                main_svg = select_main_svg(svg_elements)
                if main_svg:
                    svg_bbox = main_svg.get("bbox", {})
                    logger.info(f"SVG bbox: {svg_bbox}")

            circles = [el for el in elements if el.get("type") == "circle"]

            # 只提供结构信息，不提供具体点的坐标（避免干扰VLM的视觉理解）
            structure_info = {
                "chart_type": "散点图矩阵 (Scatterplot Matrix)",
                "total_circles": len(circles),
                "svg_bbox": svg_bbox,  # SVG容器的位置和大小
                "note": "请主要通过观察截图来分析，以上信息仅供参考"
            }

            logger.info(f"Found {len(circles)} circles, providing structure info (not individual coords)")

            # 3. 构建VLM prompt
            if return_coords:
                prompt = f"""请分析这张图表，完成以下任务：{task_description}

**图表结构信息**（仅供参考）：
{structure_info}

**任务要求**：
1. **主要通过观察截图**来理解图表和数据分布
2. 识别目标区域（如最密集的区域）
3. 估算目标区域的边界框坐标

**坐标系统说明**：
- 图表的SVG容器位置：x={svg_bbox.get('x', 0)}, y={svg_bbox.get('y', 0)}
- SVG容器大小：width={svg_bbox.get('width', 600)}, height={svg_bbox.get('height', 600)}
- 请返回相对于SVG容器左上角的坐标（SVG内部坐标）

返回JSON格式：
{{
  "understanding": "你对图表的理解",
  "analysis": "你的分析过程（描述你在截图中看到了什么，为什么选择这个区域）",
  "target_region": [x1, y1, x2, y2],  // 目标区域的边界框（SVG内部坐标）
  "confidence": 0.0-1.0
}}

**重要**：
- 主要依靠视觉观察，不要被结构信息限制
- target_region应该基于你在截图中看到的实际位置
- x1,y1是左上角，x2,y2是右下角
"""
            else:
                prompt = f"""请分析这张图表：{task_description}

**图表结构信息**（仅供参考）：
{structure_info}

请返回你的分析结果（JSON格式）：
{{
  "understanding": "你对图表的理解",
  "analysis": "你的详细分析"
}}
"""

            # 4. 调用VLM
            vlm = VLMClient()
            response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )

            logger.info(f"VLM response: {response}")

            # 5. 处理返回结果，转换坐标
            result = {
                "understanding": response.get("understanding", ""),
                "analysis": response.get("analysis", ""),
                "dom_data": {"total_circles": len(circles)},
            }

            if return_coords and "target_region" in response:
                svg_region = response.get("target_region")  # SVG内部坐标
                logger.info(f"VLM returned SVG region: {svg_region}")

                # 转换SVG坐标到标准化坐标(0-1000)
                if svg_bbox and svg_region:
                    from newAgent.src.core.viewport import viewport
                    viewport.sync_from_browser(browser)

                    svg_x = svg_bbox.get("x", 0)
                    svg_y = svg_bbox.get("y", 0)

                    # SVG内部坐标 -> 屏幕像素坐标
                    screen_x1 = svg_x + svg_region[0]
                    screen_y1 = svg_y + svg_region[1]
                    screen_x2 = svg_x + svg_region[2]
                    screen_y2 = svg_y + svg_region[3]

                    logger.info(f"Screen pixel coords: [{screen_x1}, {screen_y1}, {screen_x2}, {screen_y2}]")

                    # 屏幕像素坐标 -> 标准化坐标(0-1000)
                    norm_x1, norm_y1 = viewport.pixel_to_norm(int(screen_x1), int(screen_y1))
                    norm_x2, norm_y2 = viewport.pixel_to_norm(int(screen_x2), int(screen_y2))
                    normalized_region = [norm_x1, norm_y1, norm_x2, norm_y2]

                    logger.info(f"Normalized coords (0-1000): {normalized_region}")

                    result["target_region"] = normalized_region
                    result["svg_region"] = svg_region  # 保留原始SVG坐标供调试
                else:
                    # 如果没有SVG bbox信息，假设VLM返回的已经是标准化坐标
                    logger.warning("No SVG bbox found, assuming VLM returned normalized coords")
                    result["target_region"] = svg_region

                result["confidence"] = response.get("confidence", 0.5)

            return {
                "success": True,
                "result": result,
                "error": None,
            }

        except Exception as e:
            logger.error(f"Perceive with coords failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出技能实例
perceive_with_coords = PerceiveWithCoordsSkill()
