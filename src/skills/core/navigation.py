"""
导航技能
包含滚动、缩放、平移等导航操作
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.utils.logger import logger
from newAgent.src.core.viewport import viewport
import time


class ScrollSkill:
    """滚动技能"""

    name = "scroll"
    description = "滚动页面。可以垂直或水平滚动。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "delta_x": {"type": "number", "description": "水平滚动量", "default": 0},
            "delta_y": {"type": "number", "description": "垂直滚动量", "default": 0},
        },
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行滚动

        Args:
            browser: 浏览器管理器
            params: {"delta_x": float, "delta_y": float}

        Returns:
            执行结果
        """
        try:
            delta_x = params.get("delta_x", 0)
            delta_y = params.get("delta_y", 0)

            logger.info(f"Scroll: delta_x={delta_x}, delta_y={delta_y}")

            # 执行滚动
            browser.scroll(int(delta_x), int(delta_y))

            time.sleep(0.3)  # 等待滚动完成

            return {
                "success": True,
                "result": {"delta_x": delta_x, "delta_y": delta_y},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Scroll failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


class ZoomSkill:
    """缩放技能"""

    name = "zoom"
    description = "缩放页面或图表。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "factor": {
                "type": "number",
                "description": "缩放因子 (>1放大, <1缩小)",
                "default": 1.2,
            },
            "center_x": {
                "type": "number",
                "description": "缩放中心x坐标(0-1000)",
                "default": 500,
            },
            "center_y": {
                "type": "number",
                "description": "缩放中心y坐标(0-1000)",
                "default": 500,
            },
        },
        "required": ["factor"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行缩放

        Args:
            browser: 浏览器管理器
            params: {"factor": float, "center_x": float, "center_y": float}

        Returns:
            执行结果
        """
        try:
            factor = params.get("factor", 1.2)
            center_x = params.get("center_x", 500)
            center_y = params.get("center_y", 500)

            logger.info(f"Zoom: factor={factor}, center=({center_x}, {center_y})")

            # 使用JavaScript执行缩放
            script = f"""
            (function() {{
                const factor = {factor};
                document.body.style.transform = `scale(${{factor}})`;
                document.body.style.transformOrigin = '{center_x}px {center_y}px';
            }})();
            """

            browser.execute_script(script)

            time.sleep(0.3)  # 等待缩放完成

            return {
                "success": True,
                "result": {"factor": factor, "center": [center_x, center_y]},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Zoom failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


class PanSkill:
    """平移技能"""

    name = "pan"
    description = "平移视图（用于可拖拽的图表）。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "from_x": {"type": "number", "description": "起始x坐标(0-1000)"},
            "from_y": {"type": "number", "description": "起始y坐标(0-1000)"},
            "to_x": {"type": "number", "description": "目标x坐标(0-1000)"},
            "to_y": {"type": "number", "description": "目标y坐标(0-1000)"},
        },
        "required": ["from_x", "from_y", "to_x", "to_y"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行平移

        Args:
            browser: 浏览器管理器
            params: {"from_x": float, "from_y": float, "to_x": float, "to_y": float}

        Returns:
            执行结果
        """
        try:
            viewport.sync_from_browser(browser)

            from_x = params.get("from_x")
            from_y = params.get("from_y")
            to_x = params.get("to_x")
            to_y = params.get("to_y")

            if None in [from_x, from_y, to_x, to_y]:
                return {"success": False, "result": None, "error": "Missing coordinates"}

            # 转换为像素坐标
            from_x_pixel, from_y_pixel = viewport.norm_to_pixel(from_x, from_y)
            to_x_pixel, to_y_pixel = viewport.norm_to_pixel(to_x, to_y)

            logger.info(
                f"Pan: from({from_x_pixel}, {from_y_pixel}) to({to_x_pixel}, {to_y_pixel})"
            )

            # 执行拖拽
            browser.page.mouse.move(from_x_pixel, from_y_pixel)
            browser.page.mouse.down()
            browser.page.mouse.move(to_x_pixel, to_y_pixel)
            browser.page.mouse.up()

            time.sleep(0.3)  # 等待平移完成

            return {
                "success": True,
                "result": {
                    "from": [from_x_pixel, from_y_pixel],
                    "to": [to_x_pixel, to_y_pixel],
                },
                "error": None,
            }

        except Exception as e:
            logger.error(f"Pan failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出技能实例
scroll = ScrollSkill()
zoom = ZoomSkill()
pan = PanSkill()
