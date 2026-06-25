# 坐标系统详解

这是 scatter-brush 技能使用的坐标系统参考文档。

## 三层坐标系统

scatter-brush 使用三个不同的坐标系统，需要在它们之间进行转换。

### 1. 标准化坐标（Normalized Coordinates）

**范围**：0-1000
**用途**：技能间通信
**优点**：与屏幕分辨率无关

```
(0, 0) -------- (1000, 0)
  |               |
  |               |
(0, 1000) ---- (1000, 1000)
```

**使用场景**：
- 技能的输入输出参数
- 与其他技能通信
- 配置文件中的坐标

### 2. 像素坐标（Pixel Coordinates）

**范围**：0-viewport_width / 0-viewport_height
**用途**：浏览器内部坐标
**优点**：与 DOM 元素对应

```
(0, 0) -------- (viewport_width, 0)
  |                    |
  |                    |
(0, viewport_height) - (viewport_width, viewport_height)
```

**使用场景**：
- D3 Brush API
- SVG 元素坐标
- getBoundingClientRect() 返回的坐标

### 3. 屏幕坐标（Screen Coordinates）

**范围**：0-screen_width / 0-screen_height
**用途**：鼠标操作
**优点**：与物理鼠标对应

```
(0, 0) -------- (screen_width, 0)
  |               |
  |               |
(0, screen_height) - (screen_width, screen_height)
```

**使用场景**：
- pyautogui 鼠标操作
- 物理鼠标位置
- 浏览器窗口位置

## 坐标转换

### 标准化 → 像素

```python
def norm_to_pixel(x_norm, y_norm, viewport_width, viewport_height):
    """将标准化坐标转换为像素坐标"""
    x_pixel = (x_norm / 1000) * viewport_width
    y_pixel = (y_norm / 1000) * viewport_height
    return x_pixel, y_pixel
```

**示例**：
```
标准化坐标：(500, 500)
视口大小：1920x1080
像素坐标：(960, 540)
```

### 像素 → 标准化

```python
def pixel_to_norm(x_pixel, y_pixel, viewport_width, viewport_height):
    """将像素坐标转换为标准化坐标"""
    x_norm = (x_pixel / viewport_width) * 1000
    y_norm = (y_pixel / viewport_height) * 1000
    return x_norm, y_norm
```

**示例**：
```
像素坐标：(960, 540)
视口大小：1920x1080
标准化坐标：(500, 500)
```

### 像素 → 屏幕

```python
def pixel_to_screen(x_pixel, y_pixel, window_offset_x, window_offset_y, scale_x=1.0, scale_y=1.0):
    """将像素坐标转换为屏幕坐标"""
    x_screen = (x_pixel * scale_x) + window_offset_x
    y_screen = (y_pixel * scale_y) + window_offset_y
    return x_screen, y_screen
```

**示例**：
```
像素坐标：(960, 540)
窗口偏移：(100, 100)
缩放：(1.0, 1.0)
屏幕坐标：(1060, 640)
```

### 屏幕 → 像素

```python
def screen_to_pixel(x_screen, y_screen, window_offset_x, window_offset_y, scale_x=1.0, scale_y=1.0):
    """将屏幕坐标转换为像素坐标"""
    x_pixel = (x_screen - window_offset_x) / scale_x
    y_pixel = (y_screen - window_offset_y) / scale_y
    return x_pixel, y_pixel
```

## 完整的转换流程

```
标准化坐标 (0-1000)
    ↓ [norm_to_pixel]
像素坐标 (0-viewport)
    ↓ [+ window_offset + container_offset]
屏幕坐标 (0-screen)
    ↓ [pyautogui.moveTo()]
物理鼠标位置
```

## 特殊情况处理

### 1. SVG viewBox

当 SVG 有 viewBox 时，需要额外的转换：

```javascript
// SVG 坐标 → viewBox 坐标
if (svgNode.viewBox && svgNode.viewBox.baseVal) {
  const viewBox = svgNode.viewBox.baseVal;
  const rect = svgNode.getBoundingClientRect();

  // 计算缩放比例
  const viewBoxScaleX = viewBox.width / rect.width;
  const viewBoxScaleY = viewBox.height / rect.height;

  // 转换坐标
  const viewBoxX = (svgX - rect.left) * viewBoxScaleX + viewBox.x;
  const viewBoxY = (svgY - rect.top) * viewBoxScaleY + viewBox.y;
}
```

**示例**：
```
SVG 定义：viewBox="0 0 100 100" width="500" height="500"
屏幕显示：500x500 像素
缩放比例：100/500 = 0.2

屏幕坐标：(250, 250)
SVG 相对坐标：(250 - rect.left, 250 - rect.top) = (150, 150)
viewBox 坐标：(150 * 0.2, 150 * 0.2) = (30, 30)
```

### 2. 容器偏移

当 SVG 嵌套在多个容器中时，需要计算总偏移：

```javascript
// 计算所有父容器的偏移
let element = svgNode;
let totalOffsetX = 0;
let totalOffsetY = 0;

while (element && element !== document.body) {
  const style = window.getComputedStyle(element);
  const paddingLeft = parseFloat(style.paddingLeft) || 0;
  const paddingTop = parseFloat(style.paddingTop) || 0;
  const marginLeft = parseFloat(style.marginLeft) || 0;
  const marginTop = parseFloat(style.marginTop) || 0;

  totalOffsetX += paddingLeft + marginLeft;
  totalOffsetY += paddingTop + marginTop;

  element = element.parentElement;
}
```

### 3. 浏览器窗口位置

当浏览器窗口不在屏幕左上角时，需要考虑窗口位置：

```javascript
// 获取浏览器窗口位置
const windowPosition = {
  screenX: window.screenX || window.screenLeft || 0,
  screenY: window.screenY || window.screenTop || 0
};

// 计算屏幕坐标
const screenX = pixelX + windowPosition.screenX;
const screenY = pixelY + windowPosition.screenY;
```

### 4. 页面滚动

当页面有滚动时，需要考虑滚动偏移：

```javascript
// 获取滚动偏移
const scrollX = window.scrollX || window.pageXOffset;
const scrollY = window.scrollY || window.pageYOffset;

// 调整坐标
const adjustedX = pixelX - scrollX;
const adjustedY = pixelY - scrollY;
```

## 坐标校准

scatter-brush 在执行框选前进行坐标校准，以确保坐标的准确性：

```python
# 步骤1：获取 SVG 的屏幕位置
calibration = browser.page.evaluate(CALIBRATION_SCRIPT)

# 步骤2：提取关键信息
svg_bounds = calibration['svgBounds']
container_offset = calibration['containerOffset']
viewport_offset = calibration['viewportOffset']
viewBox = calibration['viewBox']
viewBoxScale = calibration['viewBoxScale']

# 步骤3：应用所有偏移
final_x = pixel_x + svg_bounds['left'] + container_offset['x']
final_y = pixel_y + svg_bounds['top'] + container_offset['y']

# 步骤4：如果有 viewBox，应用缩放
if viewBox:
    final_x = final_x * viewBoxScale['x'] + viewBox['x']
    final_y = final_y * viewBoxScale['y'] + viewBox['y']
```

## 常见坐标问题

### 问题1：框选位置偏移

**症状**：框选到了错误的位置

**诊断**：
1. 检查是否应用了 viewBox 缩放
2. 检查是否计算了容器偏移
3. 检查是否考虑了窗口位置

**修复**：
```python
# 打印完整的坐标转换过程
logger.info(f"norm: {region_norm}")
logger.info(f"pixel: {region_pixel}")
logger.info(f"calibration: {calibration}")
logger.info(f"final: {final_coords}")
```

### 问题2：坐标精度不足

**症状**：框选区域不够精确

**诊断**：
1. 检查浮点数精度
2. 检查坐标转换公式

**修复**：
```python
# 使用整数坐标
x_pixel = int(round(x_pixel))
y_pixel = int(round(y_pixel))
```

### 问题3：响应式布局导致坐标失效

**症状**：执行过程中坐标变得无效

**诊断**：
1. 检查浏览器是否被缩放
2. 检查窗口是否被移动
3. 检查页面是否被滚动

**修复**：
```python
# 在执行框选前快速重新校准
calibration_2 = calibrate_coordinates()

# 检查是否发生了显著变化
if has_significant_change(calibration_1, calibration_2):
    logger.warning("Layout changed, using updated calibration")
    calibration = calibration_2
```

## 坐标系统最佳实践

### 1. 始终使用标准化坐标进行通信

```python
# ✅ 好的做法
result = scatter_brush(region_norm=[250, 300, 450, 500])

# ❌ 不好的做法
result = scatter_brush(region_pixel=[500, 600, 900, 1000])
```

### 2. 在执行前进行坐标校准

```python
# ✅ 好的做法
calibration = calibrate_coordinates()
region_pixel = apply_calibration(region_norm, calibration)
execute_brush(region_pixel)

# ❌ 不好的做法
region_pixel = simple_norm_to_pixel(region_norm)
execute_brush(region_pixel)
```

### 3. 处理特殊情况

```python
# ✅ 好的做法
if has_viewBox:
    apply_viewBox_scale()
if has_container_offset:
    apply_container_offset()
if has_window_offset:
    apply_window_offset()

# ❌ 不好的做法
# 只处理简单情况，忽略特殊情况
```

### 4. 验证坐标范围

```python
# ✅ 好的做法
if x < 0 or x > viewport_width:
    logger.warning(f"Coordinate out of range: {x}")
    x = max(0, min(viewport_width, x))

# ❌ 不好的做法
# 不检查坐标范围
```


