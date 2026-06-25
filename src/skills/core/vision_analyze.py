"""
纯视觉分析技能
决策阶段使用，不涉及具体坐标获取
"""
from typing import Dict, Any
from newAgent.src.core.browser_manager import BrowserManager
from newAgent.src.utils.vlm_client import VLMClient
from newAgent.src.utils.logger import logger


class VisionAnalyzeSkill:
    """纯视觉分析技能 - 决策阶段使用"""

    name = "vision_analyze"
    description = "使用VLM进行纯视觉分析，理解页面内容并识别目标区域或交互目标。返回描述性结果，不返回具体坐标。适用于需要视觉理解和决策的任务。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "task_description": {
                "type": "string",
                "description": "任务描述（如'找到最密集的区域'或'点击导出按钮'）",
            },
        },
        "required": ["task_description"],
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行纯视觉分析

        Args:
            browser: 浏览器管理器
            params: {"task_description": str}

        Returns:
            执行结果，包含VLM的视觉分析和区域描述
        """
        try:
            task_description = params.get("task_description", "")

            if not task_description:
                return {"success": False, "result": None, "error": "Missing task_description"}

            logger.info(f"Vision analyze: task='{task_description}'")

            import re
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

            color_hint = ""
            if target_colors:
                color_list = ", ".join([f"{cn}({en})" for cn, en in target_colors])
                color_hint = f"\n**目标颜色**：{color_list}\n- 请特别注意准确识别这些颜色，不要与其他颜色混淆\n"
                logger.info(f"Target colors extracted: {[cn for cn, _ in target_colors]}")

            screenshot_path = browser.screenshot()
            logger.info(f"Screenshot saved: {screenshot_path}")

            prompt = f"""请分析这张页面截图，完成以下任务：{task_description}
{color_hint}
**第一步：任务分类**
请先判断这个任务属于哪种类型（可以是多种类型的组合）：
- **颜色筛选**：需要区分不同颜色的图元或区域
- **密度分析**：需要找到数据点或图元密集/稀疏的区域
- **异常检测**：需要找到离群点或异常值
- **相关性分析**：需要分析变量之间的关系
- **UI交互**：需要与界面元素交互（如点击按钮、展开菜单、输入文本）
- **其他**：不属于以上类型

**第二步：制定分析策略**
根据任务类型，说明应该如何分析：
- 如果涉及**颜色筛选**：
  * 仔细识别候选区域的颜色，不要混淆相近颜色
  * 如果不确定某个区域的颜色，明确说明不确定
- 如果涉及**密度分析**：
  * 观察图元分布密度
  * 比较不同区域的点数、重叠程度和间距
- 如果涉及**UI交互**：
  * 定位目标UI元素的位置
  * 识别元素类型、标签和状态

**第三步：执行分析**
1. 识别页面结构：观察图表、面板、图例、工具栏、按钮等布局
2. 如果任务涉及颜色，列出主要颜色及其对应区域
3. 根据任务类型分析目标区域或目标控件
4. 给出明确结论

**输出格式**：
返回JSON格式：
{{
  "task_types": ["颜色筛选", "密度分析"],
  "strategy": "先识别颜色分布，再比较候选区域的密度，最后确定目标区域",
  "understanding": "你对页面整体结构和关键编码方式的理解",
  "colors_identified": ["红色", "绿色", "蓝色"],
  "color_locations": {{
    "红色": ["主图左下角区域", "右侧图例附近"],
    "绿色": ["图表中部偏左区域"],
    "蓝色": ["上方子视图中心区域"]
  }},
  "analysis": "你的详细分析过程",
  "decision": "你的决策结果（描述性的）",
  "decision_type": "location|analysis|comparison|other",
  "confidence": 0.0-1.0
}}

**重要提醒**：
- 如果任务涉及颜色筛选，先建立颜色与区域的映射，再给出结论
- 对颜色识别宁可保守，也不要错误识别
- 基于纯视觉观察，不要估算具体坐标
- 空间描述优先使用通用相对位置，如左上角、右侧面板、主图中部、图例附近；只有截图明显是规则子图网格时，才使用行列描述
"""

            vlm = VLMClient()
            response = vlm.chat(
                messages=[{"role": "user", "content": prompt}],
                images=[screenshot_path],
                response_format="json"
            )

            logger.info(f"VLM response: {response}")

            task_types = response.get("task_types", [])
            strategy = response.get("strategy", "")
            colors_identified = response.get("colors_identified", [])
            color_locations = response.get("color_locations", {})

            if task_types:
                logger.info(f"Task types identified: {task_types}")
            if strategy:
                logger.info(f"Analysis strategy: {strategy}")
            if colors_identified:
                logger.info(f"Colors identified: {colors_identified}")
            if color_locations:
                logger.info(f"Color locations: {color_locations}")

            result = {
                "task_types": task_types,
                "strategy": strategy,
                "understanding": response.get("understanding", ""),
                "colors_identified": colors_identified,
                "color_locations": color_locations,
                "analysis": response.get("analysis", ""),
                "decision": response.get("decision", ""),
                "decision_type": response.get("decision_type", "other"),
                "confidence": response.get("confidence", 0.5),
            }

            return {
                "success": True,
                "result": result,
                "error": None,
            }

        except Exception as e:
            logger.error(f"Vision analyze failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


vision_analyze = VisionAnalyzeSkill()
