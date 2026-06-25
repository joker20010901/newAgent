"""
全局视觉定位技能
让 VLM 分析整个页面，决定框选位置
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.utils.logger import logger


class VisionLocateFullSkill:
    """全局视觉定位 - 让 VLM 分析整个页面并决定框选位置"""

    name = "vision_locate_full"
    description = "全局视觉定位：让 VLM 分析整个页面的截图，基于视觉理解决定应该框选的具体区域。适合需要全局分析的任务（如'找到数据最密集的区域'）。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "task_description": {
                "type": "string",
                "description": "任务描述（如'找到红色点最密集的区域'、'定位左上角的散点图'）",
            },
        },
        "required": ["task_description"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行全局视觉定位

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

            logger.info(f"Vision locate full: task='{task_description}'")

            # 1. 截取整个页面
            screenshot_path = browser.screenshot()
            logger.info(f"Screenshot saved: {screenshot_path}")

            # 2. 获取页面尺寸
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
            logger.info(f"Page size: {page_width}x{page_height}")

            # 3. 构建 VLM 提示词
            prompt = f"""
你正在分析一个可视化页面的完整截图。

**页面尺寸**：{page_width}px × {page_height}px

**任务**：{task_description}

**要求**：
1. 仔细观察整个页面的布局和数据分布
2. 确定应该框选的具体区域
3. 返回框选区域的绝对坐标（像素坐标）

**输出格式**（JSON）：
{{
    "understanding": "对页面的整体理解",
    "analysis": "目标区域的分析（为什么选择这个区域）",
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
- 确保框选区域有意义（不要太小或太大）
"""

            # 4. 调用 VLM
            vlm = VLMClient()
            response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )
            logger.info(f"VLM response: {response}")

            # 5. 解析 VLM 返回的坐标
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

            # 6. 转换为标准化坐标
            region_norm = viewport.region_pixel_to_norm([int(x1), int(y1), int(x2), int(y2)])
            logger.info(f"Normalized coords: {region_norm}")

            return {
                "success": True,
                "result": {
                    "region": region_norm,
                    "region_pixel": [int(x1), int(y1), int(x2), int(y2)],
                    "understanding": response.get("understanding", ""),
                    "analysis": response.get("analysis", ""),
                    "confidence": response.get("confidence", 0.5)
                },
                "error": None
            }

        except Exception as e:
            logger.error(f"Vision locate full failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
vision_locate_full = VisionLocateFullSkill()