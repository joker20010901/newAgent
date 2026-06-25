# 坐标系统转换标准 (Precision Grid)

本技能涉及三套独立坐标系，所有自动化换算由 `ScatterBrushExecutor` 在底层完成。

## 1. 坐标系定义

| 坐标系类型 | 范围 | 用途 |
| :--- | :--- | :--- |
| **标准化坐标 (Normalized)** | 0 - 1000 | **Agent 通信标准**。用于 `region_norm` 参数。 |
| **像素坐标 (Viewport)** | 0 - 视口宽高 | 浏览器 DOM 渲染位置。 |
| **物理坐标 (Screen)** | 0 - 屏幕宽高 | **物理降级专用**。用于 `pyautogui` 鼠标操作。 |

## 2. 核心补偿公式 (已封装)

### A. viewBox 缩放补偿
当 SVG 容器定义了 `viewBox` 时，数据空间与屏幕像素是非线性对应的：
- `Scale_X = viewBox.width / rect.width`
- `目标坐标 = (屏幕像素 - 容器偏移) * Scale_X + viewBox.x`

### B. 高 DPI 缩放补偿 (Windows 特性)
针对 Windows 系统开启 125%/150% 缩放的情况，物理鼠标位移需乘以比率：
- `物理落点 = 屏幕像素 * window.devicePixelRatio`

### C. 滚动偏移校准
所有屏幕定位必须叠加视口滚动量，防止图表不在页面顶端时错位：
- `最终 Y = 相对 Y + rect.top + window.scrollY`



## 3. 精度红线
如果 `ScatterBrushExecutor` 检测到两次校准位移超过 **5%**，或 `devicePixelRatio` 发生剧变，系统将自动判定坐标失效并尝试重新同步。