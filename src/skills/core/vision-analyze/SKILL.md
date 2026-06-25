---
name: vision-analyze
description: Analyze charts and visualizations using VLM (Vision Language Model) to understand task intent, classify task types, identify colors, and determine target regions. This skill performs pure visual analysis without returning specific coordinates - it provides descriptive decisions like "row 2 column 1 subgraph, lower-left area". Use this for understanding what needs to be done before executing precise actions.
---

# Vision Analyze

## Overview

This skill uses a Vision Language Model (VLM) to analyze charts, graphs, and data visualizations. It performs intelligent task classification, builds color-location mappings, and returns descriptive decisions that can be used by downstream skills for precise execution.

**Key innovation**: Three-step analysis process with task classification and color-location mapping to reduce VLM color confusion errors.

## When to use vision-analyze

**Use vision-analyze for:**
- Understanding user intent from natural language (e.g., "brush select the densest red points")
- Identifying task types (color filtering, density analysis, anomaly detection, correlation analysis)
- Building color-location mappings in scatter plot matrices
- Determining which subgraph or region to target
- Providing descriptive decisions for downstream skills

**Do NOT use for:**
- Getting precise pixel coordinates (use vision-locate-subgraph instead)
- Direct execution of actions (use vision-brush, click, etc.)
- DOM-based element location (use locate-region instead)

## Core workflow

### 1. Task classification

The skill first identifies what type of task the user is requesting:

```javascript
// Task types
const taskTypes = [
  "color_filtering",    // "red points", "green dots"
  "density_analysis",   // "most dense", "sparsest"
  "anomaly_detection",  // "outliers", "anomalies"
  "correlation",        // "linear correlation", "positive correlation"
  "ui_interaction"      // "click button", "input text"
];
```

### 2. Strategy formulation

Based on task type, the skill determines the analysis strategy:

**For color filtering tasks:**
- Must carefully identify colors in each region
- Build explicit color-location mapping
- Do NOT directly say "red points are at location X"
- Instead: map all colors first, then select target color

**For density analysis tasks:**
- Observe data point distribution and density
- Compare density across different regions

### 3. Color-location mapping

For tasks involving colors, the skill builds an explicit mapping:

```json
{
  "color_locations": {
    "red": ["row 4 column 1 subgraph lower-left corner"],
    "green": ["row 2 column 1 subgraph lower-left corner"],
    "blue": ["row 1 column 1 subgraph center"]
  }
}
```

This forces the VLM to identify colors separately before making decisions, reducing color confusion errors.

### 4. Return descriptive decision

The skill returns a descriptive location, not coordinates:

```json
{
  "task_types": ["color_filtering", "density_analysis"],
  "strategy": "First identify all color locations, then analyze density distribution of each color, finally select the densest region of the target color",
  "understanding": "This is a scatter plot matrix showing Iris dataset...",
  "colors_identified": ["red", "green", "blue"],
  "color_locations": {
    "red": ["row 4 column 1 subgraph lower-left corner"],
    "green": ["row 2 column 1 subgraph lower-left corner"],
    "blue": ["row 1 column 1 subgraph center"]
  },
  "decision": "row 4 column 1 subgraph, lower-left area",
  "decision_type": "location",
  "confidence": 0.95
}
```

## Usage example

```javascript
// In OpenClaw agent context
const result = await executeSkill('vision-analyze', {
  task_description: "Brush select the densest red point region"
});

console.log(result.task_types);
// ["color_filtering", "density_analysis"]

console.log(result.color_locations);
// { red: ["row 4 column 1 subgraph lower-left corner"], ... }

console.log(result.decision);
// "row 4 column 1 subgraph, lower-left area"

// Pass decision to next skill
const region = await executeSkill('vision-locate-subgraph', {
  subgraph_description: result.decision,
  task_description: "Locate the densest red points in the specified subgraph"
});
```

## Integration with other skills

**Typical workflow:**
1. **vision-analyze** → Understand task and identify target region (descriptive)
2. **vision-locate-subgraph** → Get precise coordinates within the region
3. **vision-brush** → Execute the brush selection

```javascript
// Complete workflow
async function brushDensestRedPoints() {
  // Step 1: Analyze
  const analysis = await executeSkill('vision-analyze', {
    task_description: "Brush select the densest red point region"
  });

  // Step 2: Locate
  const location = await executeSkill('vision-locate-subgraph', {
    subgraph_description: analysis.decision,
    task_description: "Locate densest red points"
  });

  // Step 3: Execute
  const result = await executeSkill('vision-brush', {
    region: location.region
  });

  return result;
}
```

## VLM prompt structure

The skill uses a carefully crafted prompt with three sections:

### Section 1: Task classification
```
Please analyze this chart and complete the following task: {task_description}

**Step 1: Task Classification**
Determine which types this task belongs to (can be multiple):
- Color filtering: requires distinguishing different colored data points
- Density analysis: requires finding dense/sparse regions
- Anomaly detection: requires finding outliers
- Correlation analysis: requires analyzing relationships between variables
- UI interaction: requires interacting with interface elements
```

### Section 2: Strategy formulation
```
**Step 2: Formulate Analysis Strategy**
Based on task type, explain how to analyze:
- If color filtering is involved:
  * Must carefully identify colors in each region
  * Explicitly state "this region has X color points"
  * Do NOT confuse similar colors (red ≠ green, red ≠ orange)
  * If uncertain about a region's color, say "uncertain" rather than guess
```

### Section 3: Execute analysis
```
**Step 3: Execute Analysis**
1. Identify chart structure
2. Identify color encoding (if task involves colors):
   - List all colors present in the chart
   - For each color, specify where it appears
   - Pay special attention to distinguishing basic colors
3. Analyze data distribution
4. Make decision
```

## Configuration

The skill extracts color keywords dynamically from the task description:

```javascript
const colorKeywords = {
  "红色": "red (bright red or orange-red)",
  "绿色": "green (obvious green)",
  "蓝色": "blue (blue or dark blue)",
  "黄色": "yellow (yellow or golden)",
  "橙色": "orange",
  "紫色": "purple (purple or magenta)",
  "灰色": "gray",
  "黑色": "black",
  "白色": "white"
};

// Extract colors mentioned in task
const targetColors = [];
for (const [cnColor, enDesc] of Object.entries(colorKeywords)) {
  if (taskDescription.includes(cnColor)) {
    targetColors.push([cnColor, enDesc]);
  }
}
```

## Error handling

**Common issues:**

1. **VLM color confusion**: Even with color mapping, VLM may still confuse colors
   - **Solution**: Use the color_locations field to verify VLM's color identification
   - **Fallback**: Consider using hybrid-probe to get DOM color data as reference

2. **Low confidence**: VLM returns confidence < 0.7
   - **Solution**: Retry with more explicit color hints
   - **Fallback**: Use DOM-based methods for precise color extraction

3. **Ambiguous task description**: User request is unclear
   - **Solution**: Ask user for clarification
   - **Example**: "brush select points" → which color? which region?

## Performance considerations

- **VLM call latency**: ~15-20 seconds per analysis
- **Screenshot size**: Compress images to < 2MB for faster upload
- **Retry strategy**: Max 2 retries with exponential backoff

## Dependencies

- VLM client (Anthropic Claude Opus 4.6 recommended)
- Screenshot capability (browser.screenshot())
- Image compression (optional, for performance)

## References

- Original implementation: `newAgent/src/skills/core/vision_analyze.py`
- Related skills: vision-locate-subgraph, vision-brush, hybrid-probe
- Research: Reflexion (self-correction through reflection)

## Version history

- v5.0 (2025-02-09): Added task classification and color-location mapping
- v4.0: Initial pure visual analysis implementation
