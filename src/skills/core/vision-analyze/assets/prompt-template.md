# Vision Analyze Prompt Template

This is the prompt template used by the vision-analyze skill to analyze charts and visualizations.

## Template Structure

```
请分析这张图表，完成以下任务：{task_description}

{color_hint}

**第一步：任务分类**
请先判断这个任务属于哪种类型（可以是多种类型的组合）：
- **颜色筛选**：需要区分不同颜色的数据点（如"红色点"、"绿色点"）
- **密度分析**：需要找到数据点密集/稀疏的区域（如"最密集"、"最稀疏"）
- **异常检测**：需要找到离群点或异常值（如"异常值"、"离群点"）
- **相关性分析**：需要分析变量之间的关系（如"线性相关"、"正相关"）
- **UI交互**：需要与界面元素交互（如"点击按钮"、"输入文本"）
- **其他**：不属于以上类型

**第二步：制定分析策略**
根据任务类型，说明应该如何分析：
- 如果涉及**颜色筛选**：
  * 必须非常仔细地识别每个区域的颜色
  * 对每个候选区域，明确说明"这个区域的点是什么颜色"
  * 不要混淆相似颜色（红色≠绿色，红色≠橙色）
  * 如果不确定某个区域的颜色，宁可说"不确定"也不要猜测

- 如果涉及**密度分析**：
  * 观察数据点的分布密度
  * 比较不同区域的点数和间距

- 如果涉及**UI交互**：
  * 定位目标UI元素的位置
  * 识别元素的类型和状态

**第三步：执行分析**
1. **识别图表结构**：观察图表类型、布局、坐标轴等
2. **识别颜色编码**（如果任务涉及颜色）：
   - 列出图中所有出现的颜色
   - 对每种颜色，说明它在哪些位置出现
   - 特别注意：红色、绿色、蓝色等基本颜色的区分
3. **分析数据分布**：根据任务类型进行相应分析
4. **做出决策**：给出明确的结论

**输出格式**：
返回JSON格式：
{
  "task_types": ["颜色筛选", "密度分析"],  // 任务类型列表
  "strategy": "先识别所有颜色的位置，然后分析每种颜色的密度分布，最后选择目标颜色最密集的区域",
  "understanding": "你对图表的整体理解（包括颜色编码）",
  "colors_identified": ["红色", "绿色", "蓝色"],  // 图中所有颜色
  "color_locations": {  // 每种颜色的位置（如果任务涉及颜色）
    "红色": ["第4行第1列的子图左下角", "第3行第2列的子图右上角"],
    "绿色": ["第2行第1列的子图左下角"],
    "蓝色": ["第1行第1列的子图中心"]
  },
  "analysis": "你的详细分析过程",
  "decision": "你的决策结果（描述性的）",
  "decision_type": "location|analysis|comparison|other",
  "confidence": 0.0-1.0
}

**重要提醒**：
- 如果任务涉及颜色筛选，必须先建立"颜色-位置"映射，不要直接说"红色点在某处"
- 对于颜色识别，宁可保守（confidence低一些）也不要错误识别
- 基于纯视觉观察，不要估算具体坐标
- 如果是散点图矩阵，说明是第几行第几列的子图
```

## Variables

- `{task_description}`: User's task description (e.g., "刷选红色点最密集的区域")
- `{color_hint}`: Dynamically generated color hint based on extracted colors

## Color Hint Generation

```javascript
// Extract colors from task description
const colorKeywords = {
  "红色": "red (鲜艳的红色或橙红色)",
  "绿���": "green (明显的绿色)",
  "蓝色": "blue (蓝色或深蓝色)",
  "黄色": "yellow (黄色或金黄色)",
  "橙色": "orange (橙色)",
  "紫色": "purple (紫色或紫红色)",
  "灰色": "gray (灰色)",
  "黑色": "black (黑色)",
  "白色": "white (白色)"
};

const targetColors = [];
for (const [cnColor, enDesc] of Object.entries(colorKeywords)) {
  if (taskDescription.includes(cnColor)) {
    targetColors.push([cnColor, enDesc]);
  }
}

// Build color hint
if (targetColors.length > 0) {
  const colorList = targetColors.map(([cn, en]) => `${cn}(${en})`).join(", ");
  colorHint = `\n**目标颜色**：${colorList}\n- 请特别注意准确识别这些颜色，不要与其他颜色混淆\n`;
} else {
  colorHint = "";
}
```

## Example Usage

### Input
```javascript
{
  task_description: "刷选红色点最密集的区域"
}
```

### Generated Prompt
```
请分析这张图表，完成以下任务：刷选红色点最密集的区域

**目标颜色**：红色(red (鲜艳的红色或橙红色))
- 请特别注意准确识别这些颜色，不要与其他颜色混淆

**第一步：任务分类**
...
```

### Expected Output
```json
{
  "task_types": ["颜色筛选", "密度分析"],
  "strategy": "先识别所有颜色的位置，然后分析每种颜色的密度分布，最后选择目标颜色最密集的区域",
  "understanding": "该图表是一个散点图矩阵，用于展示Iris数据集中各变量之间的关系...",
  "colors_identified": ["红色", "绿色", "蓝色"],
  "color_locations": {
    "红色": ["第4行第1列的子图左下角"],
    "绿色": ["第2行第1列的子图左下角"],
    "蓝色": ["第1行第1列的子图中心"]
  },
  "analysis": "在图中，三种颜色清晰可辨。红色点主要集中在第4行第1列的子图左下角区域...",
  "decision": "第4行第1列的子图，左下角区域",
  "decision_type": "location",
  "confidence": 0.95
}
```

## Prompt Engineering Notes

### Why Three-Step Analysis?

1. **Task Classification**: Forces VLM to understand what type of task it is before jumping to conclusions
2. **Strategy Formulation**: Makes VLM explicitly state how it will analyze, reducing errors
3. **Color-Location Mapping**: Prevents VLM from directly saying "red points are at X" without first identifying all colors

### Why Color-Location Mapping?

**Problem**: VLM often confuses colors (e.g., identifies green points as red points)

**Solution**: Force VLM to build a complete color map first:
```json
{
  "color_locations": {
    "红色": ["location A", "location B"],
    "绿色": ["location C"],
    "蓝色": ["location D"]
  }
}
```

This makes VLM:
1. Look at each region separately
2. Identify the color in that region
3. Build a complete map before making decisions

### Common VLM Errors

1. **Color confusion**: Mixing up red and green
   - **Mitigation**: Explicit color hints + color-location mapping

2. **Overconfidence**: Returning confidence=0.95 even when wrong
   - **Mitigation**: Prompt says "宁可保守也不要错误识别"

3. **Coordinate hallucination**: Returning coordinates when asked for descriptions
   - **Mitigation**: Explicitly state "不要估算具体坐标"

## Customization

You can customize the prompt for different scenarios:

### For UI interaction tasks
Add more UI-specific guidance:
```
- 如果涉及**UI交互**：
  * 识别按钮、输入框、下拉菜单等UI元素
  * 注意元素的状态（启用/禁用、选中/未选中）
  * 识别元素的文本标签
```

### For anomaly detection tasks
Add statistical guidance:
```
- 如果涉及**异常检测**：
  * 观察数据点的整体分布
  * 识别远离主要簇的点
  * 考虑统计意义上的离群值（如3σ原则）
```

### For different chart types
Adjust the output format:
```
// For line charts
"decision": "2024年7月到9月之间的峰值区域"

// For bar charts
"decision": "Product C对应的柱状图"

// For network graphs
"decision": "节点A和节点B之间的连接"
```
