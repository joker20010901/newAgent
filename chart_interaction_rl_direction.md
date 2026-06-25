# RL for Skill-Based Chart Interaction Agents

## 方向定位

这个方向聚焦于：

- 用强化学习提升图表交互智能体的策略能力
- 面向交互式图表网页中的多步任务
- 以 skill 为动作抽象，而不是直接学习底层鼠标轨迹

更准确的问题定义是：

> 如何让智能体在交互式图表环境中，通过多步视觉驱动决策，完成分析、定位、框选、点击、悬停等任务，并通过强化学习提升任务成功率、步骤效率和失败恢复能力。

不建议把第一篇论文的主张直接定义成“提升底层图表视觉理解能力”，更稳妥的表述是：

> 强化学习提升了图表智能体在多步图表任务中的视觉驱动决策与交互能力。

---

## 图表交互的形式

图表交互不是单一点击行为，而是一类复合任务，可以分成以下几类。

### 1. 视图操作

用于改变当前观察范围或浏览状态，包括：

- `scroll`
- `zoom`
- `pan`
- 切换子图、分页或标签页

难点在于：

- 什么时候应该改变视图
- 改变后是否更接近目标
- 是否会影响后续定位稳定性

### 2. 元素级交互

面向界面元素本身，包括：

- `click` 图例、筛选器、按钮、导出控件
- `hover` 数据点、线段、图例以触发 tooltip
- 菜单、图层、局部控件的切换

难点在于：

- 目标视觉上显著，但 DOM 语义可能弱
- 图例、按钮和图表图元常常混合出现
- 操作结果需要通过界面反馈验证

### 3. 区域级交互

这是本项目最有研究价值的一类，包括：

- `vision_brush` 框选区域
- 选中最密集簇
- 选择某种颜色类别聚集区域
- 对某个 subplot 内的局部区域进行操作

难点在于：

- 需要视觉理解图表布局
- 需要进行空间定位
- 需要执行区域动作
- 需要在执行后进行视觉验证

### 4. 分析型交互

这类任务通常先分析，再决定是否交互，包括：

- 先分析趋势，再选择目标区域
- 先识别最异常子图，再点击或框选
- 先理解颜色与图例，再决定 hover 或 click

这说明图表智能体不是单纯执行器，而是：

- 视觉分析器
- 决策器
- 交互执行器

---

## 什么是策略能力

这里的“策略能力”不是底层视觉表征，而是智能体在多步图表任务中的顺序决策能力。

### 1. 任务识别策略

智能体先判断当前任务属于哪类：

- 纯分析任务
- 定位后交互任务
- 直接交互任务
- 需要改变视图的任务

例如：

- “这个图表显示了什么趋势” -> `vision_analyze`
- “框选最密集的红色散点区域” -> `vision_analyze -> locate_region -> vision_brush`
- “点击右上角导出按钮” -> `vision_analyze -> locate_region -> click`

### 2. skill 选择策略

面对同一个目标，智能体需要决定：

- 是否直接 `click`
- 是否先 `locate_region`
- 是否先 `vision_analyze`
- 是否应该 `hover` 再继续

这是 skill-based RL 的核心。

### 3. 参数决策策略

智能体还要决定：

- 框选区域多大
- 应该如何描述目标区域
- scroll 多远
- 是否需要 zoom
- 先操作哪个子图

这部分比 skill 选择更细，但还没有下沉到底层鼠标轨迹，因此适合做中层策略学习。

### 4. 长程规划策略

有些动作不会立刻得到高 reward，但能为后续步骤创造条件，例如：

- 先滚动到图表区域
- 再识别主图
- 再定位子图
- 最后执行 brush 或 click

强化学习特别适合优化这种多步、长程 reward 的决策路径。

### 5. 恢复与重试策略

当第一次操作失败后，强策略 agent 不应机械重复，而应：

- 改变区域范围
- 更换 skill 路径
- 先分析再定位
- 提前终止错误路径并重新规划

这部分是 RL 最有潜力带来增益的地方之一。

---

## 为什么适合做 Skill-Based RL

图表任务天然具有分层动作结构，因此非常适合 skill-based RL。

建议把动作抽象成：

- `vision_analyze`
- `locate_region`
- `vision_brush`
- `click`
- `hover`
- `scroll`
- `zoom`
- `pan`
- `stop`

这样做的优势：

- 动作空间更小
- 训练更稳定
- 更容易解释
- 更适合 reward 设计
- 更容易与现有工程代码对接

相比直接输出像素级轨迹，这种 skill abstraction 更现实，也更适合第一篇论文。

---

## Chart Interaction Task Space

论文中建议把图表任务空间定义为四类。

### 1. Analysis-only Tasks

只需要理解图表，不要求执行真实交互。

例如：

- 识别趋势
- 判断异常
- 比较不同类别

### 2. Element-Centric Interaction Tasks

目标是界面元素。

例如：

- 点击图例
- 点击导出按钮
- hover 数据点查看 tooltip

### 3. Region-Centric Interaction Tasks

目标是图表中的区域。

例如：

- 框选最密集簇
- 选择特定颜色聚集区域
- 选中某子图左下角局部区域

### 4. View-Navigation Tasks

必须先改变视图再继续完成目标。

例如：

- 先 scroll 到图表
- 先 zoom 后 brush
- 先切换子图再点击

此外要强调：

> 真实图表任务往往是组合型任务，而不是单一类别。

例如：

> 在第 2 行第 3 列子图中，框选最密集的红色区域。

这个任务同时包含：

- 子图定位
- 颜色理解
- 密度分析
- 区域交互

---

## 模型学习目标

策略模型不需要直接输出底层鼠标轨迹，而应学习以下内容：

### 1. 解题路径选择

- 是否先分析
- 是否先定位
- 是否直接交互
- 是否需要改变视图

### 2. skill 序列优化

例如学会生成以下合理链路：

- `vision_analyze -> locate_region -> vision_brush`
- `vision_analyze -> click`
- `scroll -> vision_analyze -> hover`
- `locate_region -> click -> hover`

### 3. 失败恢复

面对失败后：

- 改变局部区域
- 更换 skill
- 避免无意义重复
- 提前停止错误路径

---

## Reward / Verifier 设计

图表交互任务适合设计多级 reward，而不是只有最终成败。

### 1. 终局奖励

- 任务成功：`+1.0`
- 部分成功：`+0.3 ~ +0.5`
- 失败：`0` 或 `-0.2`

### 2. 步骤奖励

- skill 执行成功：小正奖励
- 无效动作：负奖励
- 多余步骤：步长惩罚

### 3. 视觉验证奖励

可以结合 verifier 判断：

- brush 选区与目标区域的 IoU
- hover 后是否出现 tooltip
- click 后界面是否发生预期变化
- 图例状态是否正确切换

这部分可以作为论文的重要贡献点：

> 将图表交互任务转化为可训练的 reward signal。

---

## 实验要证明什么

论文核心不是证明模型更会聊天，而是证明：

> 强化学习是否让图表智能体在多步交互任务上更有效。

建议指标包括：

- `Task Success Rate`
- `Average Number of Steps`
- `Retry Count`
- `Skill Efficiency`
- `Region Accuracy / Overlap`
- `Generalization on Unseen Layouts`

---

## Baseline 设计

建议至少包含以下对比：

### 1. Rule / Prompt Planner Baseline

即当前系统已有 planner。

### 2. SFT-Only Policy

只做监督模仿，不做 RL。

### 3. RL-Enhanced Policy

论文主方法。

### 4. Direct VLM Action Baseline

可选，用于说明 skill abstraction 的价值。

通过这些 baseline，可以回答：

- 是否真的是 RL 带来的提升
- 是否只是 skill abstraction 带来的提升
- 是否只是 prompt 工程带来的改进

---

## 论文贡献点

可以写成以下几个点：

1. 定义交互式图表环境中的 chart interaction task space。
2. 提出适用于图表任务的 skill-based action space。
3. 设计面向图表交互的 reward shaping 与 verifier 机制。
4. 证明强化学习能够提升多步图表任务中的成功率、效率与恢复能力。

---

## 推荐题目风格

- `Reinforcement Learning for Skill-Based Chart Interaction Agents`
- `Improving Multi-Step Chart Task Solving with Reinforcement Learning`
- `Skill-Based Reinforcement Learning for Interactive Chart Agents`

更稳妥的主张建议围绕：

- 多步决策能力
- 图表交互成功率
- 视觉驱动决策与执行

不建议第一篇就主打：

- 提升底层图表视觉理解能力
- 通用 GUI agent 能力全面增强

---

## 适合投稿的期刊方向

最适合当前工程基础的方向包括：

- `Expert Systems with Applications`
- `Engineering Applications of Artificial Intelligence`
- `Knowledge-Based Systems`
- `Neurocomputing`

其中优先推荐前两个，因为它们更适合：

- 有明确应用场景
- 有实际系统实现
- 有强化学习与智能体方法创新
- 有图表交互实验设计

---

## 最终叙事建议

建议整篇论文的核心叙事为：

> 传统 web agent 更关注通用网页任务，而交互式图表任务具有独特的区域交互、视觉定位和多步决策难点。为此，本文提出一个 skill-based chart interaction agent，并通过强化学习优化其多步策略能力，从而提升图表任务的交互成功率与恢复能力。

---

## 一句话总结

这条研究路线最适合定义为：

> 在交互式图表环境中，将复杂任务分解为 skill-level 决策问题，并通过强化学习提升智能体的多步策略能力、交互成功率和失败恢复能力。
