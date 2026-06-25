"""
智能探针选择器
让 Agent 根据任务需求自动选择合适的探针
"""
from typing import Dict, Any, Literal
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.probe import Probe
from newAgent.src.core.hybrid_probe import HybridProbe
from newAgent.src.utils.logger import logger


ProbeType = Literal["hybrid", "full_dom"]


class ProbeSelector:
    """智能探针选择器"""

    @staticmethod
    def select_probe(browser: BrowserManager, task_context: str = "") -> Any:
        """根据任务上下文选择合适的探针

        Args:
            browser: 浏览器管理器
            task_context: 任务上下文描述

        Returns:
            选择的探针实例（HybridProbe 或 Probe）
        """
        # 分析任务上下文，决定使用哪个探针
        probe_type = ProbeSelector._analyze_task(task_context)

        if probe_type == "hybrid":
            logger.info(f"Selected HybridProbe for task: {task_context[:50]}")
            return HybridProbe(browser)
        else:
            logger.info(f"Selected full DOM Probe for task: {task_context[:50]}")
            return Probe(browser)

    @staticmethod
    def _analyze_task(task_context: str) -> ProbeType:
        """分析任务，决定使用哪种探针

        Args:
            task_context: 任务上下文

        Returns:
            探针类型
        """
        task_lower = task_context.lower()

        # 需要详细 DOM 信息的场景 → 使用完整 DOM 探针
        full_dom_keywords = [
            "颜色分布",
            "color distribution",
            "元素类型",
            "element type",
            "详细分析",
            "detailed analysis",
            "dom hint",
            "dom 提示"
        ]

        for keyword in full_dom_keywords:
            if keyword in task_lower:
                return "full_dom"

        # 默认使用轻量级混合探针
        return "hybrid"

    @staticmethod
    def get_probe_with_type(
        browser: BrowserManager,
        probe_type: ProbeType
    ) -> Any:
        """根据指定类型获取探针

        Args:
            browser: 浏览器管理器
            probe_type: 探针类型

        Returns:
            探针实例
        """
        if probe_type == "hybrid":
            return HybridProbe(browser)
        else:
            return Probe(browser)