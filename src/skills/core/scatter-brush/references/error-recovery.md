# 错误恢复策略

这是 scatter-brush 技能的错误恢复策略参考文档。

## 错误分类

scatter-brush 可能遇到的错误分为以下几类：

### 1. 坐标系统错误

**症状**：框选位置不正确

**常见原因**：
- viewBox 缩放未应用
- 容器偏移未计算
- 窗口位置未考虑

**恢复策略**：
```python
# 步骤1：诊断
calibration = calibrate_coordinates()
logger.info(f"SVG bounds: {calibration['svgBounds']}")
logger.info(f"Container offset: {calibration['containerOffset']}")
logger.info(f"ViewBox: {calibration['viewBox']}")

# 步骤2：重新计算
region_pixel = apply_full_calibration(region_norm, calibration)

# 步骤3：验证
if is_valid_region(region_pixel, calibration):
    execute_brush(region_pixel)
else:
    logger.error("Invalid region after calibration")
    return {"success": False, "error": "coordinate_error"}
```

### 2. VLM 颜色识别错误

**症状**：选择了错误颜色的点

**常见原因**：
- VLM 混淆相似颜色
- 点被其他颜色覆盖
- 颜色提示不够明确

**恢复策略**：
```python
# 步骤1：运行深度扫描
scan_result = deep_scan(region_pixel)
color_dist = scan_result['color_distribution']
dominant_color = scan_result['dominant_color']

# 步骤2：检查是否与预期匹配
if dominant_color != expected_color:
    logger.warning(f"Color mismatch: expected {expected_color}, got {dominant_color}")

    # 步骤3：生成 selection_filter
    selection_filter = {
        'color_keep': expected_color,
        'reason': f'VLM detected {dominant_color}, but expected {expected_color}',
        'color_distribution': color_dist
    }

    # 步骤4：降低置信度
    confidence -= 0.15

    return {
        'success': True,
        'selection_filter': selection_filter,
        'confidence': confidence
    }
```

### 3. 干扰层拦截

**症状**：框选无反应，图表没有变化

**常见原因**：
- 透明的 zoom-rect 拦截鼠标事件
- 其他 UI 层覆盖了 brush

**恢复策略**：
```python
# 步骤1：检测干扰层
interference = disable_interference()
logger.info(f"Disabled {interference['disabled']} interfering layers")

# 步骤2：使用 D3 brush API（不依赖鼠标事件）
brush_result = execute_brush_via_d3_api(region_pixel)

# 步骤3：验证执行结果
if not brush_result['success']:
    # 步骤4：回退到物理鼠标模拟
    logger.warning("D3 brush API failed, falling back to physical mouse")
    brush_result = execute_brush_via_mouse(region_pixel)

# 步骤5：恢复干扰层
restore_interference()

return brush_result
```

### 4. Canvas 渲染无法扫描

**症状**：深度扫描返回 0 个点

**常见原因**：
- 图表使用 Canvas 渲染
- 没有 DOM circle 元素

**恢复策略**：
```python
# 步骤1：环境检测
env = detect_environment()

if env['renderMethod'] == 'canvas':
    logger.warning("Canvas rendering detected")

    # 步骤2：尝试读取数据源
    if env.get('hasECharts'):
        # 从 ECharts 读取数据
        data = get_echarts_data()
        filtered_data = filter_by_region(data, region_pixel)

        return {
            'success': True,
            'selected_points': len(filtered_data),
            'scan_method': 'echarts_data_source'
        }
    else:
        # 步骤3：降低置信度
        logger.warning("Cannot scan Canvas chart, lowering confidence")
        confidence -= 0.2

        return {
            'success': True,
            'confidence': confidence,
            'warning': 'Canvas rendering, cannot verify selection'
        }
```

### 5. 响应式布局变化

**症状**：执行过程中坐标失效

**常见原因**：
- 浏览器被缩放
- 窗口被移动
- 页面被滚动

**恢复策略**：
```python
# 步骤1：初始校准
calibration_1 = calibrate_coordinates()

# ... 中间步骤（可能耗时 20s）...

# 步骤2：快速重新校准
calibration_2 = calibrate_coordinates()

# 步骤3：检查是否发生了显著变化
if has_significant_change(calibration_1, calibration_2):
    logger.warning("Layout changed during execution")

    # 步骤4：使用最新的校准数据
    region_pixel = apply_calibration(region_norm, calibration_2)

    # 步骤5：降低置信度
    confidence -= 0.1
else:
    # 使用原始校准数据
    region_pixel = apply_calibration(region_norm, calibration_1)

return execute_brush(region_pixel)
```

### 6. SPLOM 坐标冲突

**症状**：在散点图矩阵中框选到了错误的子图

**常见原因**：
- 子图有 transform 属性
- 坐标转换不正确

**恢复策略**：
```python
# 步骤1：检测 SPLOM 结构
is_splom = detect_splom_structure()

if is_splom:
    # 步骤2：定位目标子图
    target_subgraph = locate_target_subgraph(region_pixel)

    if not target_subgraph:
        logger.error("Could not locate target subgraph")
        return {"success": False, "error": "splom_location_failed"}

    # 步骤3：计算相对坐标
    relative_coords = calculate_relative_coords(region_pixel, target_subgraph)

    # 步骤4：在子图内执行 brush
    brush_result = execute_brush_in_subgraph(relative_coords, target_subgraph)

    return brush_result
```

## 通用错误恢复流程

```
错误发生
    ↓
[1] 诊断
    ├─ 记录错误信息
    ├─ 收集上下文数据
    └─ 确定错误类型
    ↓
[2] 选择恢复策略
    ├─ 根据错误类型选择
    └─ 准备恢复参数
    ↓
[3] 执行恢复
    ├─ 应用恢复策略
    ├─ 验证恢复结果
    └─ 记录恢复过程
    ↓
[4] 降级处理
    ├─ 如果恢复失败
    ├─ 降低置信度
    └─ 返回部分结果
    ↓
输出结果
```

## 错误恢复的最佳实践

### 1. 详细的错误日志

```python
# ✅ 好的做法
logger.error(f"Brush execution failed", extra={
    'error_type': 'coordinate_error',
    'region_norm': region_norm,
    'region_pixel': region_pixel,
    'calibration': calibration,
    'timestamp': datetime.now().isoformat()
})

# ❌ 不好的做法
logger.error("Brush failed")
```

### 2. 分层恢复策略

```python
# ✅ 好的做法
try:
    # 尝试主要方法
    result = execute_brush_via_d3_api()
except Exception as e:
    logger.warning(f"D3 API failed: {e}")
    try:
        # 尝试备选方法
        result = execute_brush_via_mouse()
    except Exception as e:
        logger.error(f"All methods failed: {e}")
        # 返回降级结果
        result = {"success": False, "error": str(e)}

# ❌ 不好的做法
result = execute_brush_via_d3_api()  # 如果失败就直接崩溃
```

### 3. 置信度调整

```python
# ✅ 好的做法
confidence = 0.95

# 如果遇到问题，逐步降低置信度
if color_mismatch:
    confidence -= 0.15
if canvas_rendering:
    confidence -= 0.2
if layout_changed:
    confidence -= 0.1

# 确保置信度不低于最小值
confidence = max(confidence, 0.5)

# ❌ 不好的做法
# 不调整置信度，即使遇到问题
```

### 4. 可恢复的错误 vs 不可恢复的错误

```python
# ✅ 好的做法
RECOVERABLE_ERRORS = [
    'color_mismatch',
    'layout_changed',
    'interference_detected'
]

UNRECOVERABLE_ERRORS = [
    'svg_not_found',
    'invalid_region',
    'timeout'
]

if error_type in RECOVERABLE_ERRORS:
    # 尝试恢复
    result = recover_from_error(error_type)
else:
    # 直接失败
    return {"success": False, "error": error_type}

# ❌ 不好的做法
# 尝试恢复所有错误，即使不可能
```

## 常见错误的快速恢复

### 错误：框选位置偏移

```python
# 快速诊断
logger.info(f"Expected region: {region_norm}")
logger.info(f"Actual region: {actual_region}")

# 快速恢复
calibration = calibrate_coordinates()
region_pixel = apply_full_calibration(region_norm, calibration)
execute_brush(region_pixel)
```

### 错误：颜色识别错误

```python
# 快速诊断
scan_result = deep_scan(region_pixel)
logger.info(f"Color distribution: {scan_result['color_distribution']}")

# 快速恢复
selection_filter = {
    'color_keep': expected_color,
    'color_distribution': scan_result['color_distribution']
}
return {"success": True, "selection_filter": selection_filter}
```

### 错误：框选无反应

```python
# 快速诊断
interference = disable_interference()
logger.info(f"Disabled {interference['disabled']} layers")

# 快速恢复
brush_result = execute_brush_via_d3_api(region_pixel)
restore_interference()
return brush_result
```

## 7. 死循环陷阱（CriticalError 协议）

**症状**：Agent 不断打开关闭页面，无法完成任务

**根因**：错误恢复策略（重开页面）与物理降级形成正反馈循环：

```
物理降级 execute_brush 失败
    → error-recovery 触发"重开页面"
    → 页面仍处于 OAuth / 网关错误状态
    → 再次尝试 execute_brush
    → 再次失败 → 再次重开页面
    → 无限循环
```

**恢复策略**：

```python
# 在执行物理降级前调用健康检查
try:
    executor._check_browser_health()
    result, confidence = executor.physical_mouse_fallback(screen_coords, confidence)

except CriticalError as e:
    # CriticalError 必须终止任务，不得重试
    logger.critical(f"Unrecoverable browser error: {e}")
    return {
        'success': False,
        'error': str(e),
        'error_type': 'critical_browser_error',
        'recoverable': False,
        'user_message': "浏览器环境异常，请检查页面状态后重试。"
    }
    # ❌ 不要：再次重开页面
    # ❌ 不要：重试 execute_brush
    # ❌ 不要：catch 后继续执行
```

**健康检查判定规则**：

| 检查项 | 判定方式 | 结果 |
|-------|---------|------|
| Tab 存活 | `page.title()` 是否抛出异常 | 异常 → CriticalError |
| 页面报错 | Title/URL 含 401/403/404/500/oauth | 匹配 → CriticalError |
| 空白页面 | `page.title()` 为空字符串 | 空 → CriticalError |
| 正常页面 | 以上均不满足 | 通过，继续降级 |

**可恢复 vs 不可恢复分类（v1.5 最终版）**：

```python
RECOVERABLE_ERRORS = [
    'color_mismatch',           # 颜色识别错误，可重新定位
    'layout_changed',           # 布局变化，重新校准即可
    'interference_detected',    # 干扰层，禁用后重试
    'coordinate_drift',         # 坐标漂移但页面健康
    'd3_brush_failed',          # D3 注入失败但页面正常，可降级物理鼠标
]

UNRECOVERABLE_ERRORS = [
    'svg_not_found',
    'invalid_region',
    'timeout',
    'critical_browser_error',   # ← v1.4：页面失效（OAuth/网关/Tab关闭）
    'circuit_breaker_triggered',# ← v1.5：连续 2 次 evaluate() 失败熔断
]

# ⚠️ 关键约束：UNRECOVERABLE_ERRORS 触发时，禁止执行以下任何操作：
# ❌ 重开浏览器页面
# ❌ 重试 execute_brush()
# ❌ 等待后重试（sleep + retry 循环）
# ✅ 立即终止任务，返回 { success: False, recoverable: False }，告知用户
```

**熔断触发证据**（日志关键词）：
- `CIRCUIT BREAKER TRIGGERED` — 确认熔断已触发
- `consecutive evaluate() failures` — 连续失败次数
- 出现上述日志时，上层调用方必须立即停止并上报

## 错误监控和告警

### 监控指标

```python
# 记录错误统计
error_stats = {
    'total_errors': 0,
    'by_type': {},
    'recovery_success_rate': 0.0,
    'average_confidence': 0.0
}

# 更新统计
error_stats['total_errors'] += 1
error_stats['by_type'][error_type] = error_stats['by_type'].get(error_type, 0) + 1

# 计算恢复成功率
if recovered:
    error_stats['recovery_success_rate'] = recovered_count / error_stats['total_errors']
```

### 告警规则

```python
# 如果错误率过高，发出告警
if error_stats['total_errors'] > 10:
    error_rate = error_stats['total_errors'] / total_operations
    if error_rate > 0.1:  # 10% 错误率
        logger.warning(f"High error rate: {error_rate:.1%}")
        # 发送告警
        send_alert(f"Scatter-brush error rate: {error_rate:.1%}")
```

## 参考资源

- [Python 异常处理](https://docs.python.org/3/tutorial/errors.html)
- [日志最佳实践](https://docs.python.org/3/howto/logging.html)
- [错误恢复模式](https://en.wikipedia.org/wiki/Error_recovery)

## 版本历史

- **v1.2 (2026-03-10)** - 熔断机制：连续 2 次 evaluate() 失败触发 circuit_breaker_triggered，强化 UNRECOVERABLE 禁止操作清单
- **v1.1 (2026-03-10)** - 新增第 7 类错误：死循环陷阱（CriticalError 协议），补充 UNRECOVERABLE_ERRORS 分类
- **v1.0 (2025-02-09)** - 初始版本，包含 6 种常见错误的恢复策略