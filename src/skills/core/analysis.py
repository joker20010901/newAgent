"""
分析技能
包含截图、分析、比较等分析操作
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.probe_selector import ProbeSelector
from newAgent.src.utils.logger import logger
from datetime import datetime


class ScreenshotSkill:
    """截图技能"""

    name = "screenshot"
    description = "对当前页面或指定区域进行截图。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "full_page": {
                "type": "boolean",
                "description": "是否全页截图",
                "default": False,
            },
            "path": {
                "type": "string",
                "description": "保存路径（可选，自动生成）",
                "default": None,
            },
        },
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行截图

        Args:
            browser: 浏览器管理器
            params: {"full_page": bool, "path": str}

        Returns:
            执行结果
        """
        try:
            full_page = params.get("full_page", False)
            path = params.get("path")

            logger.info(f"Screenshot: full_page={full_page}")

            # 执行截图
            screenshot_path = browser.screenshot(path=path, full_page=full_page)

            return {
                "success": True,
                "result": {"path": screenshot_path},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Screenshot failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


class AnalyzeSkill:
    """分析技能"""

    name = "analyze"
    description = "分析当前页面，获取DOM信息和视觉特征。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "probe_type": {
                "type": "string",
                "description": "探针类型 (auto, hybrid, full_dom, general；兼容旧值 d3)",
                "enum": ["auto", "hybrid", "full_dom", "general", "d3"],
                "default": "auto",
            }
        },
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行分析

        Args:
            browser: 浏览器管理器
            params: {"probe_type": str}

        Returns:
            执行结果
        """
        try:
            probe_type = params.get("probe_type", "auto")

            logger.info(f"Analyze: probe_type={probe_type}")

            if probe_type == "auto":
                probe = ProbeSelector.select_probe(browser, "analyze current page")
            elif probe_type == "hybrid":
                probe = ProbeSelector.get_probe_with_type(browser, "hybrid")
            elif probe_type in ["full_dom", "d3", "general"]:
                probe = ProbeSelector.get_probe_with_type(browser, "full_dom")
                if probe_type == "general":
                    probe.inject_general_probe()
            else:
                return {"success": False, "result": None, "error": f"Unsupported probe_type: {probe_type}"}

            if probe_type in ["full_dom", "d3"]:
                probe.inject_d3_probe()

            data = probe.get_data()
            hint = probe.generate_hint(data)

            return {
                "success": True,
                "result": {"data": data, "hint": hint},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Analyze failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


class WaitSkill:
    """等待技能"""

    name = "wait"
    description = "等待指定时间，用于等待页面加载或动画完成。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "milliseconds": {
                "type": "number",
                "description": "等待时间（毫秒）",
                "default": 1000,
            }
        },
        "required": ["milliseconds"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行等待

        Args:
            browser: 浏览器管理器
            params: {"milliseconds": int}

        Returns:
            执行结果
        """
        try:
            milliseconds = params.get("milliseconds", 1000)

            logger.info(f"Wait: {milliseconds}ms")

            # 执行等待
            browser.wait(milliseconds)

            return {
                "success": True,
                "result": {"waited": milliseconds},
                "error": None,
            }

        except Exception as e:
            logger.error(f"Wait failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出技能实例
screenshot = ScreenshotSkill()
analyze = AnalyzeSkill()
wait = WaitSkill()
