---
name: scatter-brush
description: 在散点图上执行精确的框选操作，支持多种任务类型。通过视觉分析确定目标区域，然后执行单框选择。返回标准化坐标和选中点的统计信息。
---

# Scatter Brush 技能

## 概述

**scatter-brush** 是一个专门为散点图设计的框选技能。它不仅仅是简单的鼠标拖拽，而是一个完整的**视觉理解 → 区域定位 → 精确执行**的工程化流程。

### 核心创新

1. **意图驱动的操作** - 根据用户意图（观察 vs 动作）选择不同的执行策略
2. **单框约束下的多任务支持** - 在大多数UI只支持单框选择的现实约束下，支持8种不同的动作任务类型
3. **会话状态管理** - 对于细化操作，追踪上一次框选结果，支持迭代式调整
4. **生产级鲁棒性** - 解决六个"生存陷阱"

### 关键约束

⚠️ **重要限制**：大多数图表页面只支持**单个框选区域**，不支持同时返回多个框。

## 何时使用 scatter-brush

### ✅ 使用场景

- **钻取 (Drill-down)** - "把这个区域的点选出来"
- **颜色筛选 (Color Filtering)** - "把红色的点选出来"
- **密度分析 (Density Analysis)** - "选出点最密集的聚集簇"
- **异常检测 (Outlier)** - "把离群点/异常值选出来"
- **特征与语义 (Feature/Semantic)** - "选出'高收入且年轻'的点"或"满足X条件的点"
- **假设检验 (Hypothesis)** - "验证这个假设，选出相关的点"
- **对比分析 (Comparison)** - "对比这两个区域"（需顺序执行两次框选）
- **细化调整 (Refinement)** - "调整上次的选择，扩大/缩小区域"
- **排除反选 (Exclusion)** - "把除了这个区域外的点都选出来"

### ❌ 不使用场景

- **观察任务（QA）** - "红色和绿色哪个更多？" → 使用 vision-analyze
- **获取精确坐标** - 使用 vision-locate-subgraph
- **DOM元素定位** - 使用 locate-region

## 任务判定决策矩阵

为了准确区分任务类型，VLM 必须严格基于以下决策矩阵进行 `action_type` 和精度的分配：

| 任务类型 | 核心触发词 (Keywords) | 视觉/逻辑关注点 | 框选精度要求 |
|---------|---------------------|----------------|-------------|
| **钻取 (Drill-down)** | "选出"、"查看这里"、"这个区域" | 区域边界的完整性 | 中（覆盖目标区即可） |
| **颜色筛选 (Color Filtering)** | "红色"、"蓝色"、"特定颜色" | 颜色-位置映射的准确性 | 高（需避开杂色点） |
| **密度分析 (Density Analysis)** | "密集"、"稀疏"、"簇"、"聚集" | 像素堆叠程度、透明度 | 中（聚焦核心簇） |
| **异常检测 (Outlier)** | "离群"、"异常"、"孤立"、"偏离" | 远离中心群体的孤立像素 | 极高（点对点精准覆盖） |
| **特征与语义 (Feature/Semantic)** | "高收入"、"年轻"、"满足条件" | 坐标轴标签与方位的对应关系 | 中（符合语义区间） |
| **假设检验 (Hypothesis)** | "验证"、"假设"、"是否相关" | 变量分布的趋势与聚类边界 | 中（覆盖假设检验的核心区） |
| **对比分析 (Comparison)** | "对比"、"比较"、"两个区域" | 多次框选的一致性 | 中（保证可比性） |
| **细化调整 (Refinement)** | "扩大"、"缩小"、"调整"、"修正" | 上一次框选的状态 | 高（基于增量调整） |
| **排除反选 (Exclusion)** | "除了"、"排除"、"不包括" | 补集区域的完整性 | 中（避免遗漏） |

🧠 **语义分类准则 (Reasoning Protocol)**

当用户请求没有明确关键词时，Agent 应基于视觉上下文进行自主划分，下面是一些例子：
- **孤立性判断**：若目标点在视觉上远离群体 → [异常检测] (Outlier)
- **局部性判断**：若用户提到”这一块”、”这里”且无属性描述 → [钻取] (Drill-down)
- **密度感官**：若目标区域存在颜色叠加或视觉阻塞 → [密度分析] (Density)
- **属性暗示**：若提到数值逻辑（如”大于XX的”） → [语义特征] (Semantic)

⚙️ **属性叠加准则 (Constraint Composition)**

当判定为复合任务时，执行参数取各任务要求的**最大严苛度**：
- **精度**：取最高（如包含异常检测，全局使用极高精度）
- **采样密度**：取最密（如包含颜色筛选，使用 20px 步长）
- **校准频率**：取最频繁（如包含细化任务，执行双重校准）
- **容错阈值**：取最严格（如包含假设检验，置信度阈值提升至 0.85+）

**判定优先级**：
1. 先检查是否包含颜色关键词 → 颜色筛选
2. 再检查是否包含密度/异常关键词 → 密度分析/异常检测
3. 最后检查语义关键词 → 特征/语义

**组合任务**：一个任务可能同时属于多种类型，如"选出红色点最密集的区域" = 颜色筛选 + 密度分析

### 多任务类型冲突处理

当一个请求涉及多种任务类型时，采用**属性叠加**而非单选策略：

**冲突解决优先级**：

| 优先级 | 维度 | 处理原则 | 示例 |
|-------|------|---------|------|
| **P0（最高）** | 精度约束 | 取最高精度要求 | 若包含"异常检测"，全局使用极高精度 |
| **P1** | 安全性 | 强制开启防护 | 涉及颜色/语义时，必须禁用干扰层 |
| **P2** | 覆盖策略 | 取并集 | 先框选大范围，再用 selection_filter 过滤 |
| **P3** | 执行性能 | 按需采样 | 仅在需要时执行深度扫描 |

**决策示例**：

```
用户请求："选出右侧那堆红色的离群点"
任务类型：[颜色筛选] + [异常检测] + [密度分析]
执行策略：
  - 精度：极高（异常检测要求）
  - 深度扫描：开启（颜色筛选要求）
  - 采样步长：密集（密度分析要求）
```

**视觉权重动态调整**：
- 若目标区域点非常密集 → 自动提升 [密度分析] 权重，使用质心扩展算法
- 若用户提到数值条件 → 优先对齐坐标轴的 [语义特征]，而非视觉簇

## 核心工作流

```
用户请求
    ↓
[步骤1] 意图分类
    ├─ 观察任务 → vision-analyze
    └─ 动作任务 → 继续
    ↓
[步骤2] 视觉分析 (vision-analyze)
    ├─ 任务分类
    ├─ 策略制定
    └─ 颜色-位置映射
    ↓
[步骤3] 区域定位 (vision-locate-subgraph)
    ├─ 解析描述性决策
    ├─ 获取子图边界
    └─ 返回精确坐标
    ↓
[步骤4] 坐标校准 (scatter-brush)
    ├─ 动态锁定目标SVG容器（elementsFromPoint，解决多SVG冲突）
    ├─ 检测 viewBox 比例
    ├─ 计算容器偏移
    └─ 应用坐标变换
    ↓
[步骤5] 干扰层处理 + D3版本探测 (scatter-brush)
    ├─ 检测透明拦截层
    ├─ 临时禁用 pointer-events
    └─ 探测 D3 版本（v3 vs v4+）
    ↓
[步骤6] 执行框选 (scatter-brush)
    ├─ 优先：D3 brush API 注入（版本自适应，解决 datum is not a function）
    └─ 备选：物理鼠标模拟（精度红线触发时强制降级）
    ↓
[步骤7] 深度扫描 (scatter-brush)
    ├─ 采样点分析
    ├─ 颜色分布统计
    └─ 生成 selection_filter
    ↓
[步骤8] 恢复干扰层 (scatter-brush)
    └─ 恢复 pointer-events
    ↓
输出：执行结果 + selection_filter
```

## 参数规范

### 输入参数

```json
{
  "task_description": "string (必需)",
  "visual_anchor_pixel": "[cx, cy] (必需，Step 3 输出的目标区域中心点屏幕坐标，强制传递给 Step 4.0 用于 SVG 锁定；缺失时提前报错，禁止静默回退到 querySelector)",
  "action_type": "string (可选)",
  "session_id": "string (可选)",
  "confidence_threshold": "number (可选, 默认0.7)",
  "refinement_mode": "boolean (可选, 默认false)",
  "enable_color_filter": "boolean (可选, 默认true)"
}
```

⚠️ **`visual_anchor_pixel` 强制传递规则**：

Step 3（vision-locate-subgraph）输出的 `center_pixel` 字段必须原样传入 Step 4.0，不得省略。若 Step 3 因置信度不足未能输出中心点，应在此处终止流程并上报错误，而非静默降级 —— 静默降级会重新引入多 SVG 冲突陷阱。

### 输出格式

```json
{
  "success": true,
  "action_type": "drill-down",
  "region_norm": [250, 300, 450, 500],
  "region_pixel": [500, 600, 900, 1000],
  "selected_points": {
    "total": 45,
    "by_color": {
      "red": 42,
      "green": 2,
      "blue": 1
    }
  },
  "selection_filter": {
    "color_distribution": {"red": 42, "green": 2, "blue": 1},
    "dominant_color": "red",
    "scan_method": "elementsFromPoint_sampling"
  },
  "execution_time_ms": 2500,
  "error": null
}
```

## 六个生存陷阱与解决方案

### 陷阱1：SVG viewBox 与 viewport 的比例陷阱

**问题描述**：

许多 D3 图表定义了 `viewBox="0 0 100 100"`，但实际在屏幕上显示为 500px 宽。如果直接把像素坐标传给 d3.brush，而 brush 是基于 viewBox（数据空间）定义的，框选会严重缩放。

**风险场景**：

```html
<svg viewBox="0 0 100 100" width="500" height="500">
  <circle cx="50" cy="50" r="3" fill="red"/>
</svg>
```

**解决方案**：

在坐标校准脚本中检测 viewBox 并计算缩放比例：

```javascript
const viewBox = svgNode.viewBox.baseVal;
const rect = svgNode.getBoundingClientRect();

// 计算缩放比例
const viewBoxScaleX = viewBox.width / rect.width;   // 100 / 500 = 0.2
const viewBoxScaleY = viewBox.height / rect.height; // 100 / 500 = 0.2

// 转换公式
const svgX = (screenX - rect.left) * viewBoxScaleX + viewBox.x;
const svgY = (screenY - rect.top) * viewBoxScaleY + viewBox.y;
```

---

### 陷阱2：D3 内部的"隐形成分"干扰

**问题描述**：

D3 经常会生成一些透明的矩形（如用于捕获缩放事件的 `zoom-rect`）盖在最上层。当 Agent 模拟鼠标按下并拖拽时，点击的可能不是存放数据点的层，而是被这个透明层拦截了。

**执行后果**：

- 屏幕上出现了框选动作，但图表没有任何反应
- 没有变色、没有联动

**解决方案**：

**优先采用 JS 注入调用 d3.brush 接口**，而不是物理模拟鼠标。

执行流程：
1. **检测干扰层**：查找 `rect[class*="zoom"]`、`rect[class*="overlay"]` 等
2. **临时禁用**：设置 `pointer-events: none`
3. **执行框选**：调用 D3 brush API（不依赖鼠标事件）
4. **恢复**：恢复 `pointer-events`

详细实现见 **OpenClaw 实现指南 → Step 6**。

---

### 陷阱3：数据点的"重叠"与"颜色检测脱节"

**问题描述**：

两个独立的失败原因共同导致"找到红色点数量: 0"：

**原因 A——元素类型不全**：深度扫描仅遍历 `circle`，但 D3 散点图经常用 `path`（自定义形状）、`rect`（方块点）或 `ellipse` 渲染数据点，导致统计缺失。

**原因 B——颜色格式陷阱**：`el.getAttribute('fill')` 只能拿到 HTML 属性值。D3 图表颜色往往通过 CSS 类或 `style` 属性定义，此时 `getAttribute` 返回 `null`；即便不为空，D3 也常用 `rgb(255,0,0)` 而非字符串 `red`，直接字符串比较永远为假。

**执行后果**：

- 深度扫描返回 0 个点，`color_distribution` 为空
- VLM 只能依赖截图分析，精度大幅下降
- 用户选了红色，结果联动出来全是蓝色数据

**解决方案**：

**三重修复**，缺一不可：

1. **多元素类型**：选择器改为 `circle, path, rect, ellipse`
2. **`getComputedStyle` 替代 `getAttribute`**：`window.getComputedStyle(el).fill` 始终返回浏览器计算后的真实颜色，格式统一为 `rgb(r, g, b)`
3. **RGB 语义化分类器**：解析 `rgb()` 的 R/G/B 分量，按主导分量归类为语义色名（`red / green / blue / yellow / orange / purple / cyan / gray`），避免 `#ff0000` 与 `rgb(255,0,0)` 不一致的问题

**位置兜底**（`path`/`rect` 无 `cx/cy` 属性）：优先 `cx/cy`，其次 `getBBox()`，最后 `getBoundingClientRect()`。

详细实现见 **OpenClaw 实现指南 → Step 7**。

---

### 陷阱4：深度扫描的"隐藏图层"陷阱

**问题描述**：

虽然 `elementsFromPoint` 很强大，但如果 D3 使用了 `pointer-events: none` 或者使用了 Canvas 渲染点位，DOM 树上可能根本没有 circle 元素。高性能图表（如处理 10w+ 点）通常会把点画在 Canvas 上。

**风险场景**：

```javascript
// 高性能图表使用 Canvas 渲染
const canvas = document.querySelector('canvas');
const ctx = canvas.getContext('2d');
// 所有点都画在 Canvas 上，DOM 中没有 circle 元素
```

**补救措施**：

在执行引擎中增加**环境检测**。检测逻辑：

1. 检查 `document.querySelectorAll('circle').length`
2. 若为 0，尝试检测：
   - Canvas 元素
   - ECharts 实例（`window.echarts.getInstanceByDom()`）
   - Plotly 实例（`window.plotly`）
3. 根据检测结果选择合适的扫描策略

详细实现见 **OpenClaw 实现指南 → Step 5.1**。

**处理策略**：

- **Canvas 渲染**：无法直接获取点的颜色，降低置信度，依赖 VLM 分析
- **ECharts**：通过实例读取 `option.series[0].data`，坐标反向过滤
- **其他库**：记录警告，使用备选方案

---

### 陷阱5：响应式布局导致的"快照失效"

**问题描述**：

Agent 在执行流程中（20s+）如果用户缩放了浏览器窗口。`rect.getBoundingClientRect()` 改变了，导致第 4 步算出的 `pixel_coord` 变成了一片空白区域。

**风险场景**：

```
时间 T0：Agent 获取坐标校准数据
  ├─ SVG 位置：(100, 100)
  ├─ SVG 大小：500x500
  └─ 计算框选坐标：(250, 250)
  ↓
时间 T0+20s：用户缩放浏览器窗口
  ├─ SVG 位置：(150, 150)  ← 改变了！
  ├─ SVG 大小：600x600     ← 改变了！
  └─ 但 Agent 仍然使用旧坐标 (250, 250)
  ↓
结果：框选到了错误的位置
```

**补救措施**：

在第 6 步执行前，**强制重新执行一次快速校准**（步骤4），不要复用 20 秒前的校准数据。

**双重校准策略**：

1. 执行流程开始时做第一次校准，记录 SVG 位置和尺寸
2. 在执行框选前（Step 6 之前）重新调用 Step 4.1 获取最新 SVG 位置
3. 若新旧坐标偏差超过 **5%**，使用新坐标替换旧坐标
4. 否则沿用原校准数据

```javascript
// 校准脚本（Step 4.1，执行两次）
const svg = document.querySelector('svg');
const rect = svg.getBoundingClientRect();
// 返回: { left: rect.left, top: rect.top, width: rect.width, height: rect.height }
```

若发现两次校准差异 > 5%，说明用户在执行期间调整了窗口，应以第二次结果为准。

---

### 陷阱6：多子图矩阵（SPLOM）的"局部坐标"冲突

**问题描述**：

在散点图矩阵中，每个子图可能有自己的 `<g transform="translate(x,y)">`。d3.brush 可能不是绑定在全局 SVG 上，而是绑定在每个子图的 `<g>` 容器上。

**风险场景**：

```html
<!-- 散点图矩阵结构 -->
<svg viewBox="0 0 1000 1000">
  <!-- 第1行第1列子图 -->
  <g transform="translate(0, 0)">
    <g class="brush"></g>
    <circle cx="50" cy="50" r="3"/>
  </g>

  <!-- 第1行第2列子图 -->
  <g transform="translate(250, 0)">
    <g class="brush"></g>
    <circle cx="50" cy="50" r="3"/>
  </g>

  <!-- 第2行第1列子图 -->
  <g transform="translate(0, 250)">
    <g class="brush"></g>
    <circle cx="50" cy="50" r="3"/>
  </g>
</svg>
```

问题：如果我们在全局 SVG 上创建 brush，它不会正确处理子图内的坐标。

**补救措施**：

在执行框选步骤中，增加**父容器递归检测**：

1. **检测 SPLOM 结构**：查找所有带 `transform` 属性的 `<g>` 元素
2. **定位目标子图**：根据坐标找到包含目标区域的子图
3. **计算相对坐标**：将全局坐标转换为子图内的相对坐标
4. **在子图内执行 brush**：在正确的容器上创建和执行 brush

**核心逻辑**：

```javascript
// 检测 SPLOM
const subgraphs = svg.selectAll('g[transform]');
const isSPLOM = subgraphs.size() > 1;

if (isSPLOM) {
  // 遍历子图，找到包含目标坐标的那个
  subgraphs.each(function() {
    const transform = d3.select(this).attr('transform');
    // 解析 translate(x, y)，检查目标坐标是否在范围内
    // 若匹配，在该子图内执行 brush，坐标需转换为相对坐标
  });
}
```

**安全退避 (Safe Fallback)**：

若 SPLOM 递归查找失败（如无法解析 transform 或未找到匹配子图）：
1. **降级到全局坐标模式**：在整个 SVG 上执行 brush，使用原始坐标
2. **降低置信度**：confidence -= 0.3
3. **警告用户**：`"SPLOM subgraph detection failed, using global coordinates. Please verify selection manually."`
4. **记录错误**：输出 SPLOM 结构信息供调试

详细实现逻辑较复杂，建议参考 D3.js 的 transform 解析和坐标转换文档。

---

## OpenClaw 实现指南

### 核心约束

OpenClaw 的限制条件：
- **20秒超时** - 单个evaluate()调用不能超过20秒
- **复杂JavaScript限制** - 不支持多行脚本、箭头函数、复杂逻辑
- **JSON转义问题** - 某些特殊字符需要特殊处理

---

### 强制执行协议 (Enforcement Protocol)

以下四条规则具有**最高优先级**，任何推理路径均不得违反：

**规则 1 — 禁止样式替代**

严禁以修改 DOM 样式（`setAttribute('fill', ...)` / `style.stroke` / CSS class 修改）代替执行 D3 Brush。任务目标必须触发图表系统的联动状态（数据过滤、高亮、跨图联动），视觉颜色变化不等于任务完成。

> 反例：`svg.selectAll('circle').style('fill', 'red')` ← 这只是改颜色，图表没有任何联动，属于**任务失败而非成功**。

**规则 2 — 强制版本探测**

Step 6.2 的 brush 注入脚本必须**自带版本判断逻辑**（`const isV3 = d3.version && d3.version.startsWith('3')`），不依赖外部传参，不允许跳过 Step 5.3 后直接套用 v4+ 模板。`d3.brush is not a function` 报错是规则 2 被违反的直接证据。

**规则 3 — 颜色语义闭环**

颜色判定权重（高 → 低）：用户意图描述 > VLM 语义裁定（基于 `raw_rgb_samples`）> 脚本 RGB 阈值（`classifyColor`）。脚本的 `suggested_dominant` 仅作参考，VLM 有权否定并重新定位区域。

**规则 4 — 熔断机制**

若 `browser.page.evaluate()` 连续 **2 次**返回以下任一错误，立即触发 `CriticalError`，终止整个任务，绝对禁止自动重开页面：
- `errorCode=UNAVAILABLE`
- `Target closed`
- `Session closed`
- `net::ERR_*`

---

### 分步执行策略

**关键思想**：将完整的执行流程分解为多个简单的evaluate()调用，每个调用保持在5秒以内。参考前面的"核心工作流"章节了解整体流程。

### JS 片段参考

以下是各步骤在浏览器中执行的 JS，每段独立调用，控制在 5 秒内。

**Step 4.0：动态锁定目标SVG容器**

当页面存在多个 SVG 实例时（如主图旁有缩略图、图例），`document.querySelector('svg')` 会命中错误的节点。

策略：利用视觉分析出的目标区域**中心点**调用 `elementsFromPoint`，逆向获取真实容器 DOM 节点。

```javascript
// center_x / center_y 为 Step 3 输出的视觉中心（屏幕像素坐标）
const center_x = {center_x};
const center_y = {center_y};
const elements = document.elementsFromPoint(center_x, center_y);
let targetSvg = null;
for (const el of elements) {
    if (el.tagName === 'svg') { targetSvg = el; break; }
    const closest = el.closest('svg');
    if (closest) { targetSvg = closest; break; }
}
// 未命中时降级到 querySelector
if (!targetSvg) targetSvg = document.querySelector('svg');
return targetSvg
    ? { found: true, id: targetSvg.id, className: targetSvg.className.baseVal || '' }
    : { found: false };
```

**注意**：后续 Step 4.1 ~ Step 6 的所有脚本，应通过返回的 `id` 或 `className` 精确选中该 SVG，而非再次 `querySelector('svg')`。

---

**Step 4.1：获取 SVG 位置**

```javascript
const svg = document.querySelector('svg');
if (!svg) return null;
const rect = svg.getBoundingClientRect();
return { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
```

**Step 4.2：获取容器偏移**

```javascript
const svg = document.querySelector('svg');
let totalOffsetX = 0, totalOffsetY = 0;
let element = svg;
while (element && element !== document.body) {
    const style = window.getComputedStyle(element);
    totalOffsetX += parseFloat(style.paddingLeft) || 0;
    totalOffsetY += parseFloat(style.paddingTop) || 0;
    element = element.parentElement;
}
return { x: totalOffsetX, y: totalOffsetY };
```

**Step 4.3：检测 viewBox**

```javascript
const svg = document.querySelector('svg');
if (!svg || !svg.viewBox || !svg.viewBox.baseVal) return null;
const vb = svg.viewBox.baseVal;
return { x: vb.x, y: vb.y, width: vb.width, height: vb.height };
```

**Step 4.4：坐标换算逻辑**（根据以上三步结果计算）

```
// 输入：norm_coords [x1,y1,x2,y2]（0-1000）、svgPos、containerOffset、viewBox

// 1. 标准化坐标 → SVG 像素坐标
x1_px = (norm[0] / 1000) * svgPos.width
y1_px = (norm[1] / 1000) * svgPos.height

// 2. 若有 viewBox，应用缩放
if viewBox:
    scaleX = viewBox.width / svgPos.width
    scaleY = viewBox.height / svgPos.height
    x1_px = x1_px * scaleX + viewBox.x
    y1_px = y1_px * scaleY + viewBox.y

// 3. 加上 SVG 视口偏移 + 容器 padding 偏移
x1_screen = x1_px + svgPos.left + containerOffset.x

// ⚠️ 关键：必须包含页面滚动偏移，处理非顶置图表
x1_screen = x1_screen + window.scrollX
y1_screen = y1_px + svgPos.top + containerOffset.y + window.scrollY

// 4. 若检测到显示缩放，应用 devicePixelRatio（可选）
if devicePixelRatio !== 1:
    x1_screen = x1_screen * devicePixelRatio
    y1_screen = y1_screen * devicePixelRatio
```

**注意**：
- `window.scrollX/scrollY` 是必需的，防止页面滚动后坐标失效
- `devicePixelRatio` 处理 Windows 缩放（125%、150%）导致的物理像素偏移

**Step 5.1：检测渲染环境**

```javascript
const circleCount = document.querySelectorAll('circle').length;
const hasCanvas = document.querySelector('canvas') !== null;
return { circleCount: circleCount, hasCanvas: hasCanvas };
```

**Step 5.2：检测干扰层**

```javascript
const hasZoom = document.querySelectorAll('rect[class*="zoom"]').length > 0;
const hasOverlay = document.querySelectorAll('rect[class*="overlay"]').length > 0;
return { hasZoomRect: hasZoom, hasOverlay: hasOverlay };
```

**Step 5.3：D3 版本探测**

在执行 brush 注入前，必须先判断页面使用的 D3 版本，否则 v3/v4+ 的 API 差异会触发 `datum is not a function` 等运行时错误。

```javascript
const d3 = window.d3;
if (!d3) return { error: 'D3 not found', isV3: false, hasBrush: false };
const version = d3.version || 'unknown';
const isV3 = version.startsWith('3');
return {
    version: version,
    isV3: isV3,
    hasBrush: !!d3.brush,
    hasSvgBrush: !!(d3.svg && d3.svg.brush)
};
```

返回的 `isV3` 布尔值传入 Step 6.2，作为版本分支的选择依据。

---

**Step 6.1：禁用干扰层**

```javascript
document.querySelectorAll('rect[class*="zoom"]').forEach(function(rect) {
    rect.dataset.originalPointerEvents = rect.style.pointerEvents;
    rect.style.pointerEvents = 'none';
});
```

**Step 6.2：执行 brush**（x1/y1/x2/y2 为 Step 4.4 计算出的屏幕坐标，isV3 来自 Step 5.3）

原始写法依赖 `d3.brush()` 并可能触发 `datum is not a function`。替换为全兼容写法，**不依赖 datum()**，直接通过 `brush.move` 或 `brush.extent` 设置区域：

```javascript
(function() {
  const d3 = window.d3;
  if (!d3) return { success: false, error: 'D3 not defined' };

  const svg = d3.select('svg');
  const svgNode = svg.node();
  if (!svgNode) return { success: false, error: 'SVG not found' };

  const rect = svgNode.getBoundingClientRect();
  // x1/y1/x2/y2 为传入的屏幕坐标（Step 4.4 计算结果）
  let bx1 = {x1} - rect.left, by1 = {y1} - rect.top;
  let bx2 = {x2} - rect.left, by2 = {y2} - rect.top;

  // 应用 viewBox 缩放
  if (svgNode.viewBox && svgNode.viewBox.baseVal) {
    const vb = svgNode.viewBox.baseVal;
    const sx = vb.width / rect.width, sy = vb.height / rect.height;
    bx1 = bx1 * sx + vb.x; by1 = by1 * sy + vb.y;
    bx2 = bx2 * sx + vb.x; by2 = by2 * sy + vb.y;
  }

  const w = rect.width, h = rect.height;
  const isV3 = d3.version && d3.version.startsWith('3');

  if (!isV3 && d3.brush) {
    // D3 v4+ — 不使用 datum()，直接 call brush.move
    const brush = d3.brush().extent([[0, 0], [w, h]]);
    let brushG = svg.select('g.brush');
    if (brushG.empty()) brushG = svg.append('g').attr('class', 'brush');
    brushG.call(brush).call(brush.move, [[bx1, by1], [bx2, by2]]);
  } else if (isV3 && d3.svg && d3.svg.brush) {
    // D3 v3
    const brush = d3.svg.brush()
      .x(d3.scale.identity().domain([0, w]))
      .y(d3.scale.identity().domain([0, h]))
      .extent([[bx1, by1], [bx2, by2]]);
    let brushG = svg.select('g.brush');
    if (brushG.empty()) brushG = svg.append('g').attr('class', 'brush');
    brushG.call(brush);
  } else {
    return { success: false, error: 'No compatible D3 brush API found' };
  }

  return { success: true, method: isV3 ? 'd3v3_brush' : 'd3v4_brush',
           selection: [[bx1, by1], [bx2, by2]] };
})();
```

**Step 6.3：恢复干扰层**

```javascript
document.querySelectorAll('rect[class*="zoom"]').forEach(function(rect) {
    rect.style.pointerEvents = rect.dataset.originalPointerEvents || 'auto';
});
```

**Step 7：深度扫描**（x1/y1/x2/y2 为屏幕坐标）

⚠️ **v1.3 重要变更**：原有 `getAttribute('fill') + circle only` 方案已废弃，替换为 `getComputedStyle + 多元素 + RGB语义分类器`，彻底解决"找到红色点数量: 0"问题。

**按需采样策略**：根据任务类型调整采样密度

| 任务类型 | 采样步长 | 说明 |
|---------|---------|------|
| 钻取 (Drill-down) | 100px | 快速反馈，无需精确验证 |
| 颜色筛选 | 20px | 深度验证，避免杂色 |
| 密度分析 | 30px | 中等密度，平衡性能 |
| 异常检测 | 10px | 极细步长，点对点探测 |
| 特征/语义 | 50px | 中等步长，关注区域 |

**核心逻辑概要**（完整实现见 `execution-scripts.py`）：

```javascript
// ① 语义化颜色分类器（统一处理 rgb/hex/named color）
function classifyColor(computedFill) {
    const rgb = computedFill.match(/\d+/g);
    if (!rgb || rgb.length < 3) return computedFill;
    const [r, g, b] = rgb.map(Number);
    if (r > 150 && g < 100 && b < 100) return 'red';
    if (g > 150 && r < 100 && b < 100) return 'green';
    if (b > 150 && r < 100 && g < 100) return 'blue';
    // ... 更多颜色分支（yellow/orange/purple/cyan/gray）
    return `rgb(${r},${g},${b})`;  // 无法归类时返回原始值
}

// ② 多元素位置获取（circle/path/rect 统一接口）
function getElementCenter(el) {
    const cx = parseFloat(el.getAttribute('cx'));
    const cy = parseFloat(el.getAttribute('cy'));
    if (!isNaN(cx) && !isNaN(cy)) return { cx, cy };   // circle 专用
    const bbox = el.getBBox();                           // path/rect 通用
    return { cx: bbox.x + bbox.width / 2, cy: bbox.y + bbox.height / 2 };
}

// ③ 核心修复：getComputedStyle 替代 getAttribute('fill')
const computedFill = window.getComputedStyle(el).fill;  // 始终返回 rgb(r,g,b)
const color = classifyColor(computedFill);
```

**性能优化**：
- 钻取任务可跳过深度扫描，直接返回框选结果
- 异常检测必须执行深度扫描，确保精确覆盖
- `elementsFromPoint` 采样不足 10 个时，自动降级为全局 `querySelectorAll` 补全扫描

**VLM 颜色校验闭环（v1.4）**：

`classifyColor` 的硬编码阈值（`r > 150`）只能处理标准色，无法应对"浅粉色""米黄色"等模糊语义描述。为此，Step 7 的输出改为**原始采样汇报模式**：脚本不再直接下结论，而是将 `rgb_samples` 原始列表返回给 OpenClaw，由 VLM 结合用户意图实时裁定：

```
Step 7 输出（采样汇报模式）
    ├─ rgb_samples: [{ rawFill: "rgb(255, 182, 193)", tag: "circle", cx, cy }, ...]
    ├─ suggested_dominant: "red"     ← 脚本的初步建议（仅供参考）
    └─ instruction: "请根据以上 RGB 采样值，结合用户描述的颜色意图，判定哪些点匹配。"
                            ↓
                    OpenClaw VLM 裁定
                            ↓
                    confirmed_color / requery_region
```

若 VLM 判定采样颜色与用户意图不符，应重新生成坐标偏移并再次执行 Step 3→6，而非直接返回错误结果。

### 错误处理

每个 evaluate() 调用应设置 **5 秒超时**。若某步超时：
- 跳过该步骤，记录警告
- 继续执行后续步骤（不中断整体流程）
- Step 7 深度扫描超时时，降低置信度分数，但不影响框选结果

### 物理鼠标强制降级协议（精度红线）

以下**任一条件**满足时，放弃 `evaluate()` 注入，强制改用 `pyautogui` 物理鼠标模拟：

| 触发条件 | 检测方法 | 置信度影响 |
|---------|---------|-----------|
| JS 计算坐标与视觉预期偏差 > 10% | 双重校准对比 svgBounds | `confidence -= 0.1` |
| 嵌套 `transform` 超过 3 层 | 递归解析 `g[transform]` 计数 | `confidence -= 0.1` |
| Step 5.3 返回 `D3 not found` | `hasBrush = false` 且 `hasSvgBrush = false` | `confidence -= 0.05` |

**降级执行步骤**：

```python
# 1. 使用 Step 4.4 计算好的屏幕坐标
x1, y1, x2, y2 = screen_coords

# 2. 物理鼠标拖拽
pyautogui.moveTo(x1, y1, duration=0.2)
pyautogui.dragTo(x2, y2, duration=0.5, button='left')

# 3. 标注执行方式
result['execution_method'] = 'physical_mouse_fallback'
confidence -= 0.1  # 物理模拟固有误差
```

**安全边界**：物理降级后置信度不得低于 `0.5`，否则应终止并报告错误。

### 环境健康检查（死循环防护）

⚠️ **在执行物理降级之前，必须先通过环境健康检查**，否则可能陷入死循环：

```
物理降级失败（页面已失效）
    → error-recovery.md 触发"重开页面"
    → 页面依然失效（OAuth / 网关错误）
    → 再次触发物理降级
    → 无限循环
```

健康检查内容：

| 检查项 | 判定方式 | 失败处理 |
|-------|---------|---------|
| Tab 是否存活 | `page.title()` 是否抛出异常 | 抛出 `CriticalError`，终止任务 |
| 页面是否报错 | URL/Title 包含 401/403/404/500/oauth | 抛出 `CriticalError`，终止任务 |
| 页面是否空白 | `page.title()` 为空字符串 | 抛出 `CriticalError`，终止任务 |

`CriticalError` 是不可恢复错误，**必须终止当前任务并向用户上报**，禁止被 `try-except` 静默吞掉。

---

## 常见问题诊断

### 问题1：框选位置偏移

**症状**：框选到了错误的位置

**检查清单**：
- 是否应用了 viewBox 缩放？
- 是否计算了容器偏移？
- 是否考虑了 window.scrollX/scrollY？
- 是否是 SPLOM 结构（需要局部坐标）？

### 问题2：框选无反应

**症状**：鼠标拖拽了，但图表没有变化

**原因**：干扰层拦截了鼠标事件

**解决**：
- 使用 D3 brush API（而不是鼠标模拟）
- 禁用干扰层的 pointer-events（见 Step 6.1）

### 问题3：颜色识别错误

**症状**：选了红色，结果全是绿色

**原因**：点重叠导致 VLM 只看到表层颜色

**解决**：
- 运行深度扫描（Step 7）
- 检查 selection_filter 的 color_distribution
- 使用 dominant_color 而不是 VLM 的判断

### 问题4：Canvas 图表无法扫描

**症状**：深度扫描返回 0 个点

**原因**：Canvas 渲染，DOM 中没有 circle 元素

**解决**：
- 检测环境（Step 5.1）
- 若是 ECharts，读取数据源
- 若是纯 Canvas，降低置信度，依赖 VLM 分析

---

