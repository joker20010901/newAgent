"""
视觉分析技能
使用VLM的视觉能力分析图像并返回坐标
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.logger import logger
import re


class VisionLocateSkill:
    """视觉定位技能 - 使用VLM分析图像并返回目标区域坐标"""

    name = "vision_locate"
    description = "使用VLM的视觉能力分析截图，识别目标区域（如特定颜色的密集区域）并返回标准化坐标。适用于需要视觉理解的任务。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "target_description": {
                "type": "string",
                "description": "目标描述（如'红色点最密集的区域'、'蓝色按钮'等）",
            },
            "return_format": {
                "type": "string",
                "description": "返回格式：'region'返回矩形区域[x1,y1,x2,y2]，'point'返回单点[x,y]",
                "enum": ["region", "point"],
                "default": "region",
            },
        },
        "required": ["target_description"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行视觉定位

        Args:
            browser: 浏览器管理器
            params: {"target_description": str, "return_format": str}

        Returns:
            执行结果，包含坐标信息
        """
        try:
            target_description = params.get("target_description", "")
            return_format = params.get("return_format", "region")

            if not target_description:
                return {"success": False, "result": None, "error": "Missing target_description"}

            logger.info(f"Vision locate: target='{target_description}', format={return_format}")

            # 1. 截图
            screenshot_path = browser.screenshot()
            logger.info(f"Screenshot saved: {screenshot_path}")

            # 2. 构建VLM prompt
            if return_format == "region":
                prompt = f"""请分析这张图片，找到{target_description}。

请返回该区域的边界框坐标，使用标准化坐标系统（0-1000）。

返回格式（JSON）：
{{
  "found": true/false,
  "region": [x1, y1, x2, y2],
  "confidence": 0.0-1.0,
  "description": "对找到区域的描述"
}}

注意：
- 坐标系统：左上角(0,0)，右下角(1000,1000)
- x1,y1是左上角，x2,y2是右下角
- 如果没找到，found返回false
"""
            else:  # point
                prompt = f"""请分析这张图片，找到{target_description}的中心点。

请返回该点的坐标，使用标准化坐标系统（0-1000）。

返回格式（JSON）：
{{
  "found": true/false,
  "point": [x, y],
  "confidence": 0.0-1.0,
  "description": "对找到位置的描述"
}}

注意：
- 坐标系统：左上角(0,0)，右下角(1000,1000)
- 如果没找到，found返回false
"""

            # 3. 调用VLM
            vlm = VLMClient()
            response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )

            logger.info(f"VLM response: {response}")

            # 4. 解析结果
            if not response.get("found", False):
                return {
                    "success": False,
                    "result": None,
                    "error": f"Target not found: {response.get('description', 'No description')}"
                }

            # 提取坐标
            if return_format == "region":
                region_norm = response.get("region")
                if not region_norm or len(region_norm) != 4:
                    return {"success": False, "result": None, "error": "Invalid region format"}

                # 转换为像素坐标
                region_pixel = viewport.region_norm_to_pixel(region_norm)

                return {
                    "success": True,
                    "result": {
                        "region_norm": region_norm,
                        "region_pixel": region_pixel,
                        "confidence": response.get("confidence", 0.5),
                        "description": response.get("description", ""),
                    },
                    "error": None,
                }
            else:  # point
                point_norm = response.get("point")
                if not point_norm or len(point_norm) != 2:
                    return {"success": False, "result": None, "error": "Invalid point format"}

                # 转换为像素坐标
                point_pixel = viewport.norm_to_pixel(point_norm[0], point_norm[1])

                return {
                    "success": True,
                    "result": {
                        "point_norm": point_norm,
                        "point_pixel": point_pixel,
                        "confidence": response.get("confidence", 0.5),
                        "description": response.get("description", ""),
                    },
                    "error": None,
                }

        except Exception as e:
            logger.error(f"Vision locate failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出技能实例
vision_locate = VisionLocateSkill()
