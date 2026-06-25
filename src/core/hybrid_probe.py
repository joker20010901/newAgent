"""
混合探针 - 结合 Accessibility Tree 和轻量级 DOM
对于 UI 元素使用 A11y Tree，对于可视化图表使用轻量级 DOM
"""
from typing import Dict, Any, List
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.core.chart_utils import select_main_svg
from newAgent.src.core.viewport import viewport
from newAgent.src.utils.logger import logger


class HybridProbe:
    """混合探针 - 高效的页面信息提取"""

    def __init__(self, browser: BrowserManager):
        self.browser = browser
        self.page = browser.page

    def get_accessibility_tree(self) -> Dict[str, Any]:
        """获取 Accessibility Tree（用于 UI 元素）

        Returns:
            无障碍树数据
        """
        try:
            # Playwright 提供的 accessibility snapshot API
            snapshot = self.page.accessibility.snapshot()
            logger.info(f"Accessibility tree extracted")
            return snapshot or {}
        except Exception as e:
            logger.error(f"Failed to get accessibility tree: {e}")
            return {}

    def get_visualization_info(self) -> Dict[str, Any]:
        """获取可视化图表的轻量级信息（只提取必要的几何数据）

        Returns:
            可视化信息 {svg_elements, chart_bounds, element_count}
        """
        try:
            viewport.sync_from_browser(self.browser)
            viz_info = self.page.evaluate("""
                () => {
                    const result = {
                        svg_elements: [],
                        chart_bounds: null,
                        element_count: {
                            circles: 0,
                            paths: 0,
                            rects: 0,
                            lines: 0
                        }
                    };

                    // 1. 查找所有 SVG 元素
                    const svgs = document.querySelectorAll('svg');

                    svgs.forEach((svg, index) => {
                        const bbox = svg.getBoundingClientRect();

                        // 只提取边界信息，不提取完整 DOM
                        const svgInfo = {
                            index: index,
                            bbox: {
                                x: bbox.x,
                                y: bbox.y,
                                width: bbox.width,
                                height: bbox.height
                            },
                            viewBox: svg.getAttribute('viewBox'),
                            // 统计子元素数量（不提取具体内容）
                            children: {
                                circles: svg.querySelectorAll('circle').length,
                                paths: svg.querySelectorAll('path').length,
                                rects: svg.querySelectorAll('rect').length,
                                lines: svg.querySelectorAll('line').length,
                                groups: svg.querySelectorAll('g').length
                            }
                        };

                        result.svg_elements.push(svgInfo);

                        // 更新总计数
                        result.element_count.circles += svgInfo.children.circles;
                        result.element_count.paths += svgInfo.children.paths;
                        result.element_count.rects += svgInfo.children.rects;
                        result.element_count.lines += svgInfo.children.lines;
                    });

                    // 2. chart_bounds 由 Python 侧统一选择主 SVG，不在页面内假设第一个 SVG 是主图

                    return result;
                }
            """)

            main_svg = select_main_svg(viz_info.get("svg_elements", []))
            if main_svg:
                viz_info["chart_bounds"] = main_svg.get("bbox")

            logger.info(f"Visualization info extracted: {viz_info['element_count']}")
            return viz_info

        except Exception as e:
            logger.error(f"Failed to get visualization info: {e}")
            return {
                "svg_elements": [],
                "chart_bounds": None,
                "element_count": {}
            }

    def get_hybrid_data(self) -> Dict[str, Any]:
        """获取混合数据（A11y Tree + 轻量级可视化信息）

        Returns:
            混合数据 {accessibility, visualization, summary}
        """
        try:
            # 1. 获取 Accessibility Tree（用于 UI 元素）
            a11y_tree = self.get_accessibility_tree()

            # 2. 获取轻量级可视化信息（用于图表）
            viz_info = self.get_visualization_info()

            # 3. 生成摘要
            summary = self._generate_summary(a11y_tree, viz_info)

            result = {
                "accessibility": a11y_tree,
                "visualization": viz_info,
                "summary": summary
            }

            logger.info(f"Hybrid data extracted: {summary}")
            return result

        except Exception as e:
            logger.error(f"Failed to get hybrid data: {e}")
            return {
                "accessibility": {},
                "visualization": {},
                "summary": {}
            }

    def _generate_summary(self, a11y_tree: Dict, viz_info: Dict) -> Dict[str, Any]:
        """生成数据摘要

        Args:
            a11y_tree: 无障碍树
            viz_info: 可视化信息

        Returns:
            摘要信息
        """
        summary = {
            "has_ui_elements": bool(a11y_tree),
            "has_visualization": len(viz_info.get("svg_elements", [])) > 0,
            "svg_count": len(viz_info.get("svg_elements", [])),
            "total_elements": sum(viz_info.get("element_count", {}).values()),
            "chart_type": self._guess_chart_type(viz_info)
        }

        return summary

    def _guess_chart_type(self, viz_info: Dict) -> str:
        """根据元素类型猜测图表类型

        Args:
            viz_info: 可视化信息

        Returns:
            图表类型（如 'scatter', 'line', 'bar', 'unknown'）
        """
        counts = viz_info.get("element_count", {})

        circles = counts.get("circles", 0)
        paths = counts.get("paths", 0)
        rects = counts.get("rects", 0)
        lines = counts.get("lines", 0)

        # 简单的启发式规则
        if circles > 100:
            return "scatter_plot"  # 散点图
        elif paths > 50:
            return "line_chart"  # 折线图
        elif rects > 20:
            return "bar_chart"  # 柱状图
        elif lines > 50:
            return "network_graph"  # 网络图
        else:
            return "unknown"

    def inject_d3_probe(self):
        """兼容旧 Probe 的接口 - 注入 D3 探针（HybridProbe 不需要注入）"""
        logger.debug("HybridProbe: inject_d3_probe called (no-op)")
        pass

    def inject_general_probe(self):
        """兼容旧 Probe 的接口 - 注入通用探针（HybridProbe 不需要注入）"""
        logger.debug("HybridProbe: inject_general_probe called (no-op)")
        pass

    def get_data(self) -> Dict[str, Any]:
        """兼容旧 Probe 的接口 - 获取数据

        Returns:
            混合数据（与旧 Probe 格式兼容）
        """
        return self.get_hybrid_data()

    def generate_hint(self, data: Dict = None) -> str:
        """生成简洁的提示信息（用于 VLM）

        Returns:
            提示文本
        """
        data = self.get_hybrid_data()
        summary = data["summary"]
        viz_info = data["visualization"]

        hint_parts = []

        # 1. 页面类型
        if summary["has_visualization"]:
            chart_type = summary["chart_type"]
            hint_parts.append(f"页面包含可视化图表（类型: {chart_type}）")

        if summary["has_ui_elements"]:
            hint_parts.append("页面包含交互式 UI 元素")

        # 2. 图表信息
        if summary["has_visualization"]:
            svg_elements = viz_info["svg_elements"]
            if svg_elements:
                main_svg = select_main_svg(svg_elements)
                if main_svg:
                    bbox = main_svg["bbox"]
                    hint_parts.append(
                        f"主图表位置: ({bbox['x']:.0f}, {bbox['y']:.0f}), "
                        f"尺寸: {bbox['width']:.0f}x{bbox['height']:.0f}px"
                    )

                    children = main_svg["children"]
                    if children.get("circles", 0) > 0:
                        hint_parts.append(f"包含 {children['circles']} 个数据点")

        # 3. 总结
        hint_parts.append(f"总共 {summary['total_elements']} 个可视化元素")

        return "\n".join(hint_parts)