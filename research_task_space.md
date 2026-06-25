# Research Task Space

## Research Question

本研究将交互式图表任务建模为由视觉理解驱动的多步交互决策问题。

核心问题：

```text
How can a vision-language agent learn a skill-level interaction policy for multi-step chart tasks?
```

中文表述：

```text
视觉语言智能体如何根据当前图表截图、图表表面记忆、历史交互和任务目标，
选择合适的高层交互技能，从而稳定完成多步交互式图表任务？
```

## Application Scenarios

目标应用场景包括：

```text
interactive chart analysis
business intelligence dashboard exploration
scientific visualization inspection
web-based chart operation
notebook / report / PDF chart assistance
data literacy tutoring
accessibility-oriented chart control
```

本项目的重点不是静态 ChartQA，而是：

```text
observe -> choose interaction -> execute -> verify -> continue or stop
```

分析任务是主线之一。交互不是为了展示“会操作网页”，而是为了让智能体主动获取分析所需证据：

```text
tooltip values
selected regions
legend/filter state changes
zoomed local patterns
target subchart visibility
```

推荐应用定位：

```text
面向交互式图表和 dashboard 的多步数据分析助手
```

优先场景：

```text
BI / dashboard analysis
scientific visualization analysis
chart-reading and accessibility assistance
analyst copilot workflows
```

## Task Types

Canonical task levels:

| Task level | 中文 | Definition | Example |
|---|---|---|---|
| `analysis_only` | 纯分析 | Read/answer without changing the surface. | What trend does the chart show? |
| `element_centric` | 元素交互 | Interact with one mark, legend item, button, or control. | Hover the highest point. |
| `region_centric` | 区域交互 | Select or manipulate a chart region. | Brush the densest point cluster. |
| `view_navigation` | 视图导航 | Change the visible view before/while solving. | Zoom into the lower-right region. |
| `composed` | 组合任务 | Combine multiple interaction forms. | Click a legend item, brush a cluster, then answer. |

Interaction forms are lower-level task ingredients:

```text
analysis
element
region
view
```

A task level can contain one or more interaction forms.

## Chart Types

Core chart types for the first data collection stage:

```text
scatter
line
bar
multi_series
```

Extended chart types:

```text
heatmap
area
boxplot
map
dashboard
```

The first stage should prioritize scatter/line/bar/multi-series tasks because
they cover analysis, hover, click, brush, zoom, and pan interactions.

## Interaction Types

We describe the system in terms of interactions rather than low-level mouse actions.

Hierarchy:

```text
task level
  -> interaction form
    -> skill group
      -> skill invocation
        -> params
```

Canonical interaction groups:

| Interaction group | 中文 | Skills |
|---|---|---|
| perception | 感知理解 | `vision_analyze`, `locate_region` |
| element_interaction | 元素交互 | `click`, `hover` |
| region_interaction | 区域交互 | `vision_brush` |
| view_navigation | 视图导航 | `scroll`, `zoom`, `pan` |
| control | 控制结束 | `stop` |
| meta | 元交互 | `decompose_task`, `request_capability`, `unsupported`, `propose_new_skill`, `invalid_action` |

## Canonical Skills

Executable skills:

```text
vision_analyze
locate_region
click
hover
vision_brush
scroll
zoom
pan
stop
```

Meta skills:

```text
decompose_task
request_capability
unsupported
propose_new_skill
invalid_action
```

For research writing, these should be described as `skill-level interactions`
or `skill invocations`, not low-level actions.

## Prompt Seed Catalog

The first user-prompt seed catalog is implemented in:

```text
newAgent/src/tasks/catalog.py
newAgent/src/tasks/prompt_bank_zh.py
```

It defines:

```text
TaskSeed
TASK_SEEDS
list_task_seeds()
task_seed_by_id()
task_specs_from_seeds()
classify_user_prompt()
```

These seeds are not finished training data. They are the starting prompts for
demonstration or teacher-policy trajectory collection.

Current seed coverage:

```text
analysis_trend_basic
analysis_extreme_value
element_hover_tooltip
element_click_legend
region_brush_dense_cluster
region_brush_value_range
view_zoom_outlier
view_scroll_to_chart
composed_filter_brush_answer
composed_navigate_hover_answer
```

Chinese prompt bank for demonstration collection:

```text
ZH_TASK_PROMPTS
list_zh_task_prompts()
zh_task_prompt_by_id()
zh_task_specs_from_prompts()
```

Current Chinese prompt coverage:

```text
50 prompts total
10 analysis_only prompts
10 element_centric prompts
10 region_centric prompts
10 view_navigation prompts
10 composed prompts
```

Covered chart types:

```text
scatter
line
bar
multi_series
dashboard
```

Pilot task matrix for first-stage collection:

```text
newAgent/src/tasks/pilot_matrix.py
```

It defines:

```text
PilotTaskItem
PILOT_TASK_MATRIX
list_pilot_tasks()
pilot_task_by_id()
pilot_collection_plans()
```

Current pilot coverage:

```text
25 pilot tasks total
5 scatter tasks
5 line tasks
5 bar tasks
5 multi_series tasks
5 simple dashboard tasks
```

The pilot matrix is the recommended entry point for the first 20-50
demonstration/teacher rollouts. Each item binds:

```text
Chinese user prompt seed
chart_type
task_family
success_type
required evidence
verifier requirements
demonstration skill sequence template
```

## Data Collection Flow

Before supervised fine-tuning:

```text
TaskSeed
  -> concrete chart surface
  -> TaskSpec
  -> human/expert/teacher demonstration skills
  -> execution
  -> verifier
  -> reward
  -> policy_triplet
```

After SFT:

```text
TaskSpec
  -> student policy skill invocation
  -> execution
  -> verifier/reward
  -> RL or evaluation rollout
```
