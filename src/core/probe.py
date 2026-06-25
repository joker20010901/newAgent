"""
DOM探针模块
提供辅助性的DOM信息（非主要决策依据）
"""
from typing import Dict, List, Optional
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.utils.logger import logger


# D3.js探针脚本（用于可视化图表）- 通用版本
D3_PROBE_SCRIPT = """
(function() {
    window.__probe_data__ = {
        type: 'unknown',
        elements: [],
        metadata: {}
    };

    // 检测D3.js
    if (typeof d3 !== 'undefined') {
        window.__probe_data__.type = 'd3_chart';

        // 收集SVG元素
        const svgs = document.querySelectorAll('svg');
        const elementTypeCounts = {};

        svgs.forEach((svg, idx) => {
            const bbox = svg.getBoundingClientRect();
            window.__probe_data__.elements.push({
                type: 'svg',
                tag: 'svg',
                index: idx,
                bbox: {
                    x: bbox.x,
                    y: bbox.y,
                    width: bbox.width,
                    height: bbox.height
                }
            });

            // 通用方法：扫描所有SVG子元素
            const svgElements = svg.querySelectorAll('*');
            svgElements.forEach((el, elIdx) => {
                const rect = el.getBoundingClientRect();

                // 过滤：只保留可见元素
                if (rect.width < 1 || rect.height < 1) return;

                const computedStyle = window.getComputedStyle(el);
                const fill = el.getAttribute('fill') || computedStyle.fill || 'none';
                const stroke = el.getAttribute('stroke') || computedStyle.stroke || 'none';

                // 判断是否为可视化元素
                if ((fill && fill !== 'none') || (stroke && stroke !== 'none')) {
                    const tagName = el.tagName.toLowerCase();

                    // 统计元素类型
                    elementTypeCounts[tagName] = (elementTypeCounts[tagName] || 0) + 1;

                    // 收集元素信息（通用格式）
                    const elementData = {
                        type: tagName,
                        tag: tagName,
                        parent_svg: idx,
                        index: elIdx,
                        fill: fill,
                        stroke: stroke,
                        bbox: {
                            x: rect.left,
                            y: rect.top,
                            width: rect.width,
                            height: rect.height
                        },
                        center: [rect.left + rect.width / 2, rect.top + rect.height / 2]
                    };

                    // 保留元素特定属性（向后兼容）
                    if (tagName === 'circle') {
                        elementData.cx = parseFloat(el.getAttribute('cx') || 0);
                        elementData.cy = parseFloat(el.getAttribute('cy') || 0);
                        elementData.r = parseFloat(el.getAttribute('r') || 0);
                    } else if (tagName === 'rect') {
                        elementData.x = parseFloat(el.getAttribute('x') || 0);
                        elementData.y = parseFloat(el.getAttribute('y') || 0);
                        elementData.width = parseFloat(el.getAttribute('width') || 0);
                        elementData.height = parseFloat(el.getAttribute('height') || 0);
                    }

                    window.__probe_data__.elements.push(elementData);
                }
            });
        });

        window.__probe_data__.metadata = {
            svg_count: svgs.length,
            element_types: elementTypeCounts,
            total_elements: Object.values(elementTypeCounts).reduce((a, b) => a + b, 0)
        };
    }
})();
"""


# 通用探针脚本
GENERAL_PROBE_SCRIPT = """
(function() {
    window.__probe_data__ = {
        type: 'general',
        elements: [],
        metadata: {}
    };

    // 收集可交互元素
    const interactiveElements = document.querySelectorAll('button, a, input, select');
    interactiveElements.forEach((el, idx) => {
        const bbox = el.getBoundingClientRect();
        window.__probe_data__.elements.push({
            type: el.tagName.toLowerCase(),
            index: idx,
            text: el.textContent.trim().substring(0, 50),
            bbox: {
                x: bbox.x,
                y: bbox.y,
                width: bbox.width,
                height: bbox.height
            }
        });
    });

    window.__probe_data__.metadata = {
        interactive_count: interactiveElements.length,
        viewport: {
            width: window.innerWidth,
            height: window.innerHeight
        }
    };
})();
"""


class Probe:
    """DOM探针"""

    def __init__(self, browser: BrowserManager):
        """初始化探针

        Args:
            browser: 浏览器管理器实例
        """
        self.browser = browser

    def inject_d3_probe(self):
        """注入D3探针"""
        try:
            self.browser.inject_probe(D3_PROBE_SCRIPT)
            logger.debug("D3 probe injected")
        except Exception as e:
            logger.error(f"Failed to inject D3 probe: {e}")

    def inject_general_probe(self):
        """注入通用探针"""
        try:
            self.browser.inject_probe(GENERAL_PROBE_SCRIPT)
            logger.debug("General probe injected")
        except Exception as e:
            logger.error(f"Failed to inject general probe: {e}")

    def get_data(self) -> Dict:
        """获取探针数据

        Returns:
            探针收集的数据
        """
        try:
            data = self.browser.get_probe_data()
            logger.debug(f"Probe data retrieved: {len(data.get('elements', []))} elements")
            return data
        except Exception as e:
            logger.error(f"Failed to get probe data: {e}")
            return {}

    def generate_hint(self, data: Optional[Dict] = None) -> str:
        """生成DOM提示文本

        Args:
            data: 探针数据（可选，自动获取）

        Returns:
            简洁的提示文本
        """
        if data is None:
            data = self.get_data()

        if not data:
            return "No DOM data available"

        chart_type = data.get("type", "unknown")
        metadata = data.get("metadata", {})

        if chart_type == "d3_chart":
            svg_count = metadata.get("svg_count", 0)
            element_types = metadata.get("element_types", {})
            total_elements = metadata.get("total_elements", 0)

            # 生成元素类型摘要
            if element_types:
                type_summary = ", ".join([f"{count}个{etype}" for etype, count in element_types.items()])
                return f"SVG可视化页面，{svg_count}个SVG容器，包含{type_summary}"
            else:
                return f"SVG可视化页面，{svg_count}个SVG容器"

        elif chart_type == "general":
            interactive_count = metadata.get("interactive_count", 0)
            return f"通用页面，{interactive_count}个可交互元素"

        return "未知页面类型"
