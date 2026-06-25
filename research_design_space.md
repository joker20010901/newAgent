# Research Design Space

## 1. Focused Research Problem

本研究不做通用网页智能体，也不做纯静态 ChartQA。

聚焦问题：

```text
在交互式图表环境中，视觉语言智能体如何学习一个 skill-level interaction policy，
使其能根据当前截图、图表表面记忆、历史交互和用户目标，
选择合适的下一步交互技能，并稳定完成多步图表分析任务？
```

更窄的一句话：

```text
让 VLM 学会在交互式图表中何时分析、定位、悬停、点击、框选、缩放/平移，以及何时停止回答。
```

第一阶段不研究：

```text
通用网页自动化
任意 GUI 操作
图表生成
从数据表自动生成可视化
复杂自然语言数据查询系统
任意信息图/海报/地图
```

第一阶段研究：

```text
少数常见图表类型
少数核心图表交互
可验证的多步任务
skill-level 策略学习
```

分析任务是本研究的主线之一。这里的关键不是把系统退化为静态 ChartQA，
而是研究智能体如何通过交互主动获取图表中的分析证据：

```text
read chart
-> decide whether more information is needed
-> hover / click / brush / zoom / pan when useful
-> observe feedback
-> produce analysis or continue
```

因此，本项目的目标应用可以概括为：

```text
a multi-step data analysis assistant for interactive charts and dashboards
```

中文：

```text
面向交互式图表和 dashboard 的多步数据分析助手。
```

## 1.1 Application Scenarios

主要应用场景：

| Scenario | 中文 | Typical user need | Why interaction matters |
|---|---|---|---|
| BI / dashboard analysis | 商业智能看板分析 | 找趋势、异常、最高/最低类别、筛选后变化 | 信息常隐藏在 tooltip、legend/filter 和局部视图中 |
| Scientific visualization analysis | 科研/实验可视化分析 | 分析训练曲线、参数扫描、点簇、异常点 | 常需要放大、悬停、框选后才能获得证据 |
| Data exploration and visual analytics education | 数据探索与图表阅读教学 | 展示如何一步步读图和分析 | skill trace 能解释分析过程 |
| Accessibility-oriented chart assistance | 可访问性图表辅助 | 用自然语言替代精细鼠标操作 | 用户不必手动完成小目标悬停、图例点击或框选 |
| Analyst copilot workflow | 分析师半自动工作流 | 批量检查图表中的趋势、异常和局部区域 | 多步交互可记录、可验证、可复用 |

第一阶段最推荐的主线应用：

```text
BI / dashboard analysis
scientific visualization analysis
chart-reading assistance
```

典型任务例子：

```text
哪个地区增长最快？
点击某个系列后趋势有什么变化？
帮我找到异常波动的时间段。
框选这段密集区域并概括它的特征。
悬停最高点并读取具体数值。
放大异常点附近并判断它是否明显偏离整体趋势。
```

## 2. Literature Anchors

### Static chart understanding

ChartQA 提出图表问答需要视觉和逻辑推理，包含人工问题和从图表摘要生成的问题，但它主要是静态问答设置：

```text
chart image / chart data -> answer
```

ChartQAPro 进一步引入更多真实来源、dashboard、infographic、多种问题类型，用来逼近真实图表理解场景。

这些工作说明图表理解值得研究，但它们没有把任务显式建模为：

```text
observe -> interact -> observe feedback -> continue
```

### Visualization task and interaction taxonomies

Brehmer & Munzner 的多层 visualization task typology 区分 why / how / what，并允许复杂任务表示为相互依赖的简单任务序列。这支持我们把图表任务拆成多步交互决策。

Yi et al. 将信息可视化交互按用户意图组织，而不是按底层操作组织；其类别包括 select、explore、reconfigure、encode、abstract/elaborate、filter、connect。这支持我们以后讲 interaction，不讲低层鼠标动作。

Heer & Shneiderman 的 interactive dynamics 将交互分析任务分为 data/view specification、view manipulation、analysis process/provenance，其中 select、navigate、filter 等与我们的技能组直接相关。

### Natural-language visual analysis

Eviza 和 NL4DV 表明自然语言可以作为视觉分析接口，但它们主要关注把自然语言解析为可视分析查询、视图修改或 Vega-Lite 规格。

我们的区别是：

```text
不是把一句自然语言直接解析成最终图表查询，
而是让 VLM 在已有图表界面中进行多步 skill-level interaction。
```

### Web / GUI agents

Mind2Web 和 WebGUM 说明真实网页任务需要 demonstration trajectories、截图/HTML 观测、多步 grounded interaction。

我们的区别是：

```text
不追求通用网站覆盖，
而是在图表环境中引入 chart-specific surface memory、interaction skills、verifier 和 reward。
```

## 3. First-Stage Chart Scope

### In scope

第一阶段只建议保留这四类核心图表：

| Chart type | 中文 | Why it matters | Core interactions |
|---|---|---|---|
| `scatter` | 散点图 | cluster / outlier / region selection 最典型 | locate, hover, brush, zoom, pan |
| `line` | 折线图 | trend / peak / interval / time navigation 典型 | analyze, hover, zoom, pan, brush |
| `bar` | 柱状图 | rank / compare / extremum / category interaction 清楚 | analyze, hover, click, brush |
| `multi_series` | 多系列图 | legend / series filtering / comparison 典型 | click legend, hover, brush, compare |

### Secondary scope

`dashboard` 可以作为组合场景出现，但第一阶段只做简单 dashboard：

```text
2-4 个子图
需要滚动或定位目标子图
允许 legend/filter/hover/brush
不做复杂跨视图联动推理
```

### Out of scope for now

```text
map / geo chart
heatmap
boxplot / violin plot
infographic poster
highly decorative dashboard
3D visualization
arbitrary PDF figure panel
```

这些可以放到后续扩展，不要进入第一阶段主实验。

## 4. First-Stage Question / Task Scope

建议把用户问题聚焦到 6 类，每类都能对应明确 verifier。

| Task family | 中文 | Example | Primary verifier |
|---|---|---|---|
| `trend_summary` | 趋势概括 | 请概括这张图表的整体趋势。 | answer_quality |
| `extreme_or_outlier` | 极值/异常定位 | 找出最高点/异常点。 | answer_quality / target_visible |
| `details_on_demand` | 细节读取 | 悬停最高点，读取 tooltip。 | tooltip_visible |
| `legend_or_filter` | 图例/筛选交互 | 点击红色系列图例。 | ui_state_change |
| `region_selection` | 区域框选 | 框选最密集点簇。 | region_iou |
| `view_adjustment` | 视图调整 | 放大右下角异常点区域。 | target_visible / view_state |

组合任务由这些 family 拼接而来：

```text
legend_or_filter -> region_selection -> trend_summary
view_adjustment -> details_on_demand
scroll_to_subchart -> region_selection
```

## 5. Interaction Design Space

这里的 interaction 是用户意图层面的交互，不是底层动作。

| Interaction type | 中文 | Meaning | Canonical skills |
|---|---|---|---|
| `perception` | 感知理解 | 读图、判断目标、生成局部理解 | `vision_analyze`, `locate_region` |
| `details_on_demand` | 按需查看细节 | 悬停 mark，触发 tooltip | `hover` |
| `selection` | 选择 | 选择一个元素或图例项 | `click` |
| `region_selection` | 区域选择 | brush/lasso 一片区域 | `vision_brush` |
| `view_navigation` | 视图导航 | 改变可见范围 | `scroll`, `zoom`, `pan` |
| `control` | 控制结束 | 停止并回答/结束任务 | `stop` |
| `meta` | 元交互 | 能力不足、无法完成、建议新技能 | `request_capability`, `unsupported`, `propose_new_skill`, `invalid_action`, `decompose_task` |

推荐叙述层级：

```text
task family
  -> interaction type
    -> skill group
      -> skill invocation
        -> params
```

不要把 `click / hover / brush / zoom` 和 `analysis_only / region_centric` 放在同一层级。

## 6. Skill Set

第一阶段 canonical skills：

```text
vision_analyze
locate_region
hover
click
vision_brush
scroll
zoom
pan
stop
```

Meta skills：

```text
decompose_task
request_capability
unsupported
propose_new_skill
invalid_action
```

第一阶段不增加：

```text
type_text
drag_slider
open_dropdown
multi_select
draw_lasso
edit_axis
change_encoding
create_chart
```

原因：这些会把问题推向通用 GUI / 可视化创作，削弱研究焦点。

## 7. Observation Design Space

模型输入可逐步增强：

| Observation component | 中文 | First-stage status |
|---|---|---|
| `task` | 用户目标 | 必须 |
| `screenshot` | 当前图表截图 | 必须 |
| `surface_memory` | 图表表面记忆 | 必须 |
| `history` | 历史交互 | 必须，用于多步 |
| `backend_capabilities` | 后端能力 | 必须，防止选择不可执行技能 |
| `DOM/SVG/canvas probe` | 结构提示 | 网页场景可用 |
| `grounded_target` | 目标区域/元素 | 合成或强标注任务可用 |
| `chart data table` | 原始数据表 | 第一阶段不默认给 |

第一阶段推荐输入：

```text
task + screenshot + surface_memory + history + allowed_interactions
```

不建议第一阶段默认给完整数据表。否则任务会退化成 table QA，而不是交互式图表理解。

## 8. Supervision / Reward Design Space

训练前数据：

```text
human demonstration
teacher model demonstration
synthetic expert demonstration
```

训练信号：

| Signal | 用途 |
|---|---|
| `prompt-response` | SFT 学 skill invocation 格式和选择 |
| `verification` | 判断每步是否成功 |
| `reward` | RL 或偏好/过滤训练样本 |
| `trace history` | 学多步上下文和恢复 |

Verifier 对应关系：

```text
answer_quality     -> trend_summary / final answer
tooltip_visible    -> details_on_demand
ui_state_change    -> legend_or_filter / click
region_iou         -> region_selection
target_visible     -> view_adjustment
view_state         -> zoom / pan / scroll
```

## 9. Evaluation Design Space

第一阶段指标：

| Metric | 中文 |
|---|---|
| task success rate | 任务成功率 |
| step success rate | 单步交互成功率 |
| valid skill rate | 合法技能输出率 |
| unsupported awareness | 能力不足识别率 |
| average steps | 平均步数 |
| recovery rate | 失败后恢复率 |
| verifier score | 验证器得分 |

最小实验对比：

```text
Base VLM zero-shot
Base VLM with skill prompt
SFT on demonstration traces
SFT + verifier-guided RL
```

## 10. Recommended First Study

建议第一篇/第一阶段研究问题收敛为：

```text
Can skill-level interaction supervision improve VLM agents on
multi-step scatter/line/bar chart tasks that require tooltip reading,
legend/filter interaction, region brushing, and view navigation?
```

中文：

```text
基于 skill-level 交互监督和验证器奖励，能否提升视觉语言智能体
在散点图、折线图、柱状图和多系列图上的多步交互任务表现，
尤其是 tooltip 读取、图例/筛选点击、区域框选和视图导航？
```

推荐第一阶段任务矩阵：

| Chart type | Task families |
|---|---|
| scatter | cluster brush, outlier hover, zoom+hover |
| line | trend summary, peak hover, interval zoom/brush |
| bar | rank/extreme, bar hover, category brush |
| multi_series | legend click, series compare, legend+brush |
| simple dashboard | scroll to subchart, locate target chart, hover/brush |

这已经足够形成一个清楚的 design space，同时不会散到“任意图表智能体”。

Implemented pilot matrix:

```text
newAgent/src/tasks/pilot_matrix.py
```

Current implementation:

```text
25 pilot tasks total
5 scatter
5 line
5 bar
5 multi_series
5 simple dashboard
```

Each pilot item specifies:

```text
pilot_id
seed_id
chart_type
task_family
success_type
required_evidence
verifier_requirements
demonstration_skill_sequence
collection_priority
```

The pilot matrix should be used before broad data collection. It is the
concrete bridge from design space to demonstration trajectories.

## 11. References Checked

- ChartQA: https://arxiv.org/abs/2203.10244
- ChartQAPro: https://huggingface.co/papers/2504.05506
- Brehmer & Munzner task typology: https://www.cs.ubc.ca/labs/imager/tr/2013/MultiLevelTaskTypology/
- Yi et al. interaction taxonomy: https://www.research.ed.ac.uk/en/publications/toward-a-deeper-understanding-of-the-role-of-interaction-in-infor/
- Heer & Shneiderman interactive dynamics: https://queue.acm.org/detail.cfm?id=2146416
- Eviza: https://www.tableau.com/research/publications/eviza-natural-language-interface-visual-analysis
- NL4DV: https://www.tableau.com/research/publications/nl4dv-toolkit-generating-analytic-specifications-data-visualization-natural
- Mind2Web: https://papers.neurips.cc/paper_files/paper/2023/hash/5950bf290a1570ea401bf98882128160-Abstract-Datasets_and_Benchmarks.html
- WebGUM: https://research.google/pubs/multimodal-web-navigation-with-instruction-finetuned-foundation-models/
