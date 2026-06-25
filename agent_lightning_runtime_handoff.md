# NewAgent Agent-Lightning Runtime Handoff

## Compression Rule

When the working conversation approaches roughly 65 turns, create or update this handoff before continuing.

Reason:

```text
Codex compression has been observed to become unreliable around 80+ turns.
This file is the durable recovery point for implementation state.
```

## Current Goal

Build `newAgent` into an Agent Lightning-compatible chart interaction runtime for training `Qwen3-VL-32B-Instruct`.

The runtime should produce:

```text
task + screenshot + page_memory + history
-> policy prompt
-> structured SkillAction or meta-action
-> execution/meta handling
-> verifier result
-> reward
-> Agent Lightning prompt-response-reward triplet
```

## Completed

1. Runtime schema:

```text
TaskSpec
PageMemory
GroundedTarget
SkillAction
VerificationResult
Observation
```

2. Task classification:

```text
analysis_only
element_centric
region_centric
view_navigation
composed
```

3. Page familiarization:

```text
newAgent/src/perception/page_familiarizer.py
```

Builds `PageMemory` from screenshot path, viewport, probe data, accessibility data, SVG/chart info, controls, and candidate regions.

4. Policy protocol:

```text
newAgent/src/policy/action_parser.py
newAgent/src/policy/prompt_builder.py
newAgent/src/policy/skill_contracts.py
```

Supports executable actions and meta-actions:

```text
decompose_task
request_capability
unsupported
propose_new_skill
invalid_action
```

5. Policy runtime path:

```text
planner.decide_policy_action()
planner.execute_policy_action()
ChartEnv.policy_step()
```

This path is additive. Legacy `ChartEnv.step()` and layered planner are still available.

6. Policy verifier/reward:

```text
newAgent/src/verification/policy_verifier.py
newAgent/src/rl/reward.py
```

Verifies:

```text
action_validity
execution_success
capability_awareness
meta-action handling
```

7. Agent Lightning triplet extraction:

```text
NewAgentDatasetAdapter.extract_policy_triplets()
NewAgentLightningRunner.run_once_async(...).policy_triplets
```

Extracts:

```text
policy.request + policy.response + policy.verification + env.terminal_transition
-> policy_triplet(prompt, response, reward, metadata)
```

8. Agent Lightning policy mode:

```text
NewAgentLitAgent(policy_mode=True)
```

Runs:

```text
env.reset(task)
env.policy_step(terminal=True)
```

9. Runner-level triplet dry run:

```text
NewAgentLightningRunner.run_once_async()
-> fake Agent Lightning runner/store
-> real NewAgentDatasetAdapter
-> policy_triplets length == 1
-> exported records include policy_triplet
```

10. Optional policy rollout loop:

```text
ChartEnv.policy_rollout()
-> repeated policy_step()
-> terminal on stop/meta-action/max_steps
-> optional finish_on_success
```

`stop` is handled as a structured terminal action without invoking the low-level browser executor.
`NewAgentLitAgent(policy_mode=True)` now prefers `policy_rollout()` and falls back to `policy_step(terminal=True)` for compatibility stubs.

11. Action taxonomy:

```text
control: stop
perception: vision_analyze, locate_region
element_interaction: click, hover
region_interaction: vision_brush
view_navigation: scroll, zoom, pan
meta: decompose_task, request_capability, unsupported, propose_new_skill, invalid_action
```

`SkillAction.to_step()` includes `action_group`, and policy prompts include `allowed_skill_groups`.

12. Minimal task-family verifier split:

```text
newAgent/src/verification/element_verifier.py -> click_hit
newAgent/src/verification/region_verifier.py -> region_iou
```

`PolicyVerifier` routes by `success_type` and action skill while preserving the old execution-success fallback.

13. Synthetic verified triplet dry run:

```text
newAgent/src/tasks/synthetic/scatter.py
tests/test_synthetic_verified_triplet.py
```

Runs a synthetic scatter brush TaskSpec with ground_truth through:

```text
ChartEnv.policy_rollout()
-> region_iou verifier
-> reward
-> NewAgentDatasetAdapter.extract_policy_triplets()
```

14. Step-level policy trace/triplet alignment:

```text
ChartEnv.policy_step()
-> verifies every policy action, not only terminal actions
-> computes per-step shaped reward
-> emits policy.verification before env.policy_step/env.terminal_transition

NewAgentDatasetAdapter.extract_policy_triplets()
-> pairs each policy.request + policy.response with the following env.policy_step or env.terminal_transition
-> outputs one policy_triplet per policy step
-> includes step_index, done, transition, verification, and reward
```

15. Current-page rollout harness:

```text
newAgent/src/integration/current_page_rollout.py
tests/test_current_page_rollout.py
```

Purpose:

```text
Use an already-open BrowserManager.page/current page.
Run ChartEnv.reset(task) and policy_rollout(return_steps=True).
Collect transitions and local policy_triplets for inspection/export.
Do not replace Agent Lightning storage/training; this is a local harness for current-page rollout debugging.
```

16. Explicit task-skill policy and batch rollout inspection:

```text
newAgent/src/policy/task_skill_policy.py
newAgent/src/integration/batch_rollout.py
```

Purpose:

```text
Make task_level -> allowed/preferred/avoid skill guidance explicit in policy prompts.
Batch multiple current-page rollouts.
Export records.jsonl, policy_triplets.jsonl, and quality_report.json.
Quality report flags missing prompts, missing skill actions, missing verification, and non-positive rewards.
```

17. Expanded verifier routing:

```text
newAgent/src/verification/analysis_verifier.py -> answer_quality
newAgent/src/verification/element_verifier.py -> click_hit, tooltip_visible, ui_state_change
newAgent/src/verification/region_verifier.py -> region_iou
newAgent/src/verification/view_verifier.py -> target_visible, view_state
newAgent/src/verification/control_verifier.py -> stop and meta-action reasonableness
```

`PolicyVerifier` now routes common success_type values instead of relying only on generic execution_success fallback.

18. Backend-neutral runtime boundary:

```text
newAgent/src/runtime/backend.py
newAgent/src/runtime/factory.py
newAgent/src/runtime/image_backend.py
newAgent/tests/test_runtime_backend.py
```

Implemented:

```text
RuntimeBackend protocol
BrowserRuntimeBackend adapter for the existing BrowserManager path
ImageRuntimeBackend for static chart/image surfaces
BackendCapabilities
apply_backend_capabilities(task_spec, backend)
RuntimeBackendFactory / create_runtime_backend
```

`ChartEnv` now holds `runtime_backend` and routes observation/execution through it. The old `browser` property remains as compatibility for existing browser-based skills.

19. Surface memory compatibility:

```text
newAgent/src/rl/schema.py -> SurfaceMemory
planner.build_observation() -> page_memory + surface_memory
policy prompt -> surface_memory + legacy page_memory
```

`PageMemory` remains for compatibility, while `SurfaceMemory` provides the backend-neutral prompt surface.

20. Generic batch rollout and dataset asset packaging:

```text
newAgent/src/integration/batch_rollout.py
newAgent/src/integration/dataset_packaging.py
```

Implemented:

```text
RolloutHarness for any RuntimeBackend
BatchRolloutRunner for backend/task item lists
package_triplet_dataset() copies visual assets into dataset/assets and rewrites screenshot paths
```

21. Pre-SFT demonstration rollout:

```text
newAgent/src/integration/demonstration_rollout.py
newAgent/tests/test_demonstration_rollout.py
```

Purpose:

```text
Collect trajectories before supervised fine-tuning exists.
Actions come from externally supplied human/expert/teacher demonstrations.
The environment still builds the policy prompt, executes the supplied SkillAction, verifies the result, computes reward, and emits step-level policy_triplets.
This avoids pretending that an untrained student policy can already collect reliable autonomous rollouts.
```

Implemented:

```text
DemonstrationRolloutHarness
collect_demonstration_rollout()
normalize_demonstration_actions()
mark_demonstration_triplet()
```

Collection modes are now conceptually separated:

```text
demonstration: human/expert actions before SFT
teacher_policy: stronger model supplies actions before SFT
student_policy: fine-tuned agent collects/evaluates rollouts after SFT
```

22. Research task space and prompt seed catalog:

```text
newAgent/research_task_space.md
newAgent/src/tasks/catalog.py
newAgent/src/tasks/prompt_bank_zh.py
newAgent/tests/test_task_catalog.py
newAgent/tests/test_prompt_bank_zh.py
```

Purpose:

```text
Define the basic user prompts before trajectory collection.
Separate task levels, interaction forms, chart types, interaction groups, and canonical skills.
Make prompt seeds the starting point for demonstration/teacher trace collection.
```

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

Chinese prompt bank:

```text
ZH_TASK_PROMPTS contains 50 Chinese user prompts.
Distribution:
- 10 analysis_only
- 10 element_centric
- 10 region_centric
- 10 view_navigation
- 10 composed

Covered chart types:
scatter, line, bar, multi_series, dashboard
```

23. Literature-informed focused design space:

```text
newAgent/research_design_space.md
```

Purpose:

```text
Narrow the research from "all chart agents" to a first-stage study:
skill-level interaction policy learning for common interactive charts.
```

First-stage chart scope:

```text
scatter
line
bar
multi_series
simple dashboard as secondary scope
```

First-stage task families:

```text
trend_summary
extreme_or_outlier
details_on_demand
legend_or_filter
region_selection
view_adjustment
```

First-stage interaction types:

```text
perception
details_on_demand
selection
region_selection
view_navigation
control
meta
```

Out of scope for first stage:

```text
general GUI/web automation
chart generation
map/geo charts
heatmaps
boxplots
infographic posters
3D visualization
arbitrary PDF figure panels
```

Application positioning:

```text
Analysis tasks are a main thread.
The system should not be framed as generic web automation.
Interaction is used to actively gather evidence for chart analysis:
tooltip values, selected regions, legend/filter state changes, zoomed local patterns, and target subchart visibility.

Recommended positioning:
multi-step data analysis assistant for interactive charts and dashboards.

Priority scenarios:
BI/dashboard analysis
scientific visualization analysis
chart-reading and accessibility assistance
analyst copilot workflows
```

24. First-stage pilot task matrix:

```text
newAgent/src/tasks/pilot_matrix.py
newAgent/tests/test_pilot_matrix.py
```

Purpose:

```text
Turn the design space and Chinese prompt bank into concrete collection targets.
This is the recommended entry point before collecting the first 20-50 demonstration/teacher trajectories.
```

Implemented:

```text
PilotTaskItem
PILOT_TASK_MATRIX
list_pilot_tasks()
pilot_task_by_id()
pilot_collection_plans()
```

Coverage:

```text
25 pilot tasks total
5 scatter
5 line
5 bar
5 multi_series
5 simple dashboard
```

Each pilot item binds:

```text
seed_id
chart_type
task_family
success_type
required_evidence
verifier_requirements
demonstration_skill_sequence
collection_priority
```

TaskSeed now has inferred `task_family`, and `TaskSpec.metadata` includes it.

## Latest Test Result

From `D:/study/scholaraio/workspace/chart agent/newAgent`:

```text
python -m pytest tests/test_task_catalog.py tests/test_prompt_bank_zh.py tests/test_pilot_matrix.py -q
27 passed
```

## Key Files

```text
newAgent/agent_lightning_runtime_implementation_plan.md
newAgent/src/rl/schema.py
newAgent/src/runtime/backend.py
newAgent/src/runtime/factory.py
newAgent/src/runtime/image_backend.py
newAgent/src/tasks/classifier.py
newAgent/src/perception/page_familiarizer.py
newAgent/src/policy/action_parser.py
newAgent/src/policy/prompt_builder.py
newAgent/src/policy/skill_contracts.py
newAgent/src/verification/policy_verifier.py
newAgent/src/rl/env.py
newAgent/src/agent/planner.py
newAgent/src/integration/agentlightning_agent.py
newAgent/src/integration/agentlightning_adapter.py
newAgent/src/integration/agentlightning_runner.py
newAgent/src/integration/demonstration_rollout.py
newAgent/src/tasks/catalog.py
newAgent/src/tasks/prompt_bank_zh.py
newAgent/src/tasks/pilot_matrix.py
newAgent/research_task_space.md
newAgent/research_design_space.md
```

## Next Steps

1. Add the remaining concrete non-browser backends:

```text
PDFRuntimeBackend fixture
DesktopRuntimeBackend fixture
NotebookRuntimeBackend fixture
```

Current status:

```text
ChartEnv can run against production ImageRuntimeBackend and BrowserRuntimeBackend.
Still needed: PDF/Desktop/Notebook backends with real observe/execute/state-signal implementations.
```

2. Continue verifier split:

```text
analysis_verifier.py
view_verifier.py
meta_action_verifier.py
tooltip_visible / target_visible / answer_quality
```

3. Improve skill contracts from lightweight prompt contracts to executable validation schemas.

4. Prepare tiny SFT data generation:

```text
10-50 verified demonstration/teacher rollouts
manual trace inspection
small SFT/RL dry run
```

Current status:

```text
DemonstrationRolloutHarness can collect pre-SFT examples from supplied expert actions.
BatchCurrentPageRolloutRunner can export batch records and a first-pass quality_report.
Still needed: backend-neutral batch fixtures and deeper state-specific verifier implementations for each target runtime/backend.
```
