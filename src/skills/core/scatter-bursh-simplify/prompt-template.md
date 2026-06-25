# 视觉分析引导模板 (VLM Prompt)

当触发 `scatter-brush` 技能时，请按以下逻辑进行视觉推理：

## 第一步：目标锚定 (Spatial Grounding)
1. **看图**：根据用户描述（如“选出那堆蓝色的离群点”），在截图中定位目标簇。
2. **中心点提取**：确定该簇的几何中心，并获取其在当前截图中的像素坐标 `[cx, cy]`。
   - **注意**：这是 `visual_center` 参数，必须极其精准。

## 第二步：范围划定 (Region Mapping)
1. **边界框定**：在脑中画一个能包围所有目标点的最小矩形。
2. **归一化处理**：将该矩形的左上角 `(x1, y1)` 和右下角 `(x2, y2)` 映射到 0-1000 的标准化坐标系中。

## 第三步：参数封装 (Output Schema)
请直接输出 JSON，不要包含任何前缀、分析过程或 JS 代码建议：

```json
{
  "task_description": "{task_description}",
  "visual_center": [cx, cy],
  "region_norm": [x1, y1, x2, y2],
  "enable_color_filter": true
}