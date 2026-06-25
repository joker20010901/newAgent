# Visual-Agent-V5.0 开发指南

> **这是一个基于 Vision-First (纯视觉优先) 和 Skill-Based (技能驱动) 架构的自进化智能体系统**

---

## 📋 目录

- [快速开始](#快速开始)
- [项目结构](#项目结构)
- [核心概念](#核心概念)
- [开发环境设置](#开发环境设置)
- [常用命令](#常用命令)
- [核心模块详解](#核心模块详解)
- [代码风格指南](#代码风格指南)
- [测试说明](#测试说明)
- [代码库规范](#代码库规范)
- [关键技术点](#关键技术点)
- [故障排查](#故障排查)

---

## 🚀 快速开始

### 环境要求

- Python 3.9+
- Node.js 16+ (用于Playwright)
- Git

### 安装步骤

```bash
# 1. 克隆项目
cd newAgent

# 2. 创建虚拟环境
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 安装Playwright浏览器
playwright install chromium

# 5. 配置环境变量
cp .env.example .env
# 编辑 .env 文件，填入你的 API_KEY

# 6. 运行测试
python -m pytest tests/ -v

# 7. 启动主程序
python main.py
```

---

## 📂 项目结构

```
newAgent/                           # 项目根目录
├── 📄 README.md                    # 本文档
├── 📄 requirements.txt             # Python依赖
├── 📄 .env.example                 # 环境变量模板
├── 📄 .env                         # 环境变量（不提交）
├── 📄 .gitignore                   # Git忽略规则
├── 📄 main.py                      # 主入口（调度器）
│
├── 📂 config/                      # 配置文件
│   ├── settings.yaml               # 全局配置
│   │   # - VLM模型选择
│   │   # - 浏览器参数
│   │   # - 坐标系统配置
│   └── prompts.yaml                # System Prompts
│       # - perception_prompt
│       # - reasoning_prompt
│       # - planning_prompt
│
├── 📂 logs/                        # 运行日志（自动生成）
│   ├── app.log                     # 应用日志
│   └── screenshots/                # 运行时截图
│       ├── step_1_pre.png
│       ├── step_1_post.png
│       └── ...
│
├── 📂 storage/                     # 持久化存储
│   ├── experience.json             # Reflexion记忆库
│   │   # 格式：
│   │   # {
│   │   #   "task_id": "brush_red_dots_001",
│   │   #   "scenario": "scatter plot",
│   │   #   "action": "vision_brush",
│   │   #   "parameters": {...},
│   │   #   "success": true,
│   │   #   "feedback": "..."
│   │   # }
│   └── skill_embeddings.json       # 技能向量索引（用于RAG）
│
├── 📂 src/                         # 源代码
│   ├── __init__.py
│   │
│   ├── 📂 core/                    # 基础设施层
│   │   ├── __init__.py
│   │   ├── browser_manager.py      # Playwright封装
│   │   ├── viewport.py             # 坐标映射系统
│   │   └── probe.py                # DOM探针（辅助）
│   │
│   ├── 📂 skills/                  # 技能库（核心）
│   │   ├── __init__.py
│   │   ├── base.py                 # Skill接口定义
│   │   ├── registry.py             # 动态技能注册表
│   │   │
│   │   ├── 📂 core/                # [只读] 核心技能
│   │   │   ├── __init__.py
│   │   │   ├── vision_basic.py     # VisionBrush, Click, Hover
│   │   │   ├── navigation.py       # Scroll, Zoom, Pan
│   │   │   └── analysis.py         # Analyze, Compare
│   │   │
│   │   └── 📂 generated/           # [读写] Agent生成的技能
│   │       ├── __init__.py
│   │       └── (Agent自动生成的.py文件)
│   │
│   ├── 📂 agent/                   # 智能体大脑
│   │   ├── __init__.py
│   │   ├── planner.py              # VLM交互与决策
│   │   ├── memory.py               # Reflexion记忆管理
│   │   └── tool_retrieval.py       # 动态工具检索（RAG）
│   │
│   └── 📂 utils/                   # 工具函数
│       ├── __init__.py
│       ├── image_proc.py           # 图像处理
│       ├── logger.py               # 日志模块
│       ├── vlm_client.py           # VLM API封装
│       └── embedding.py            # 向量化工具（用于RAG）
│
└── 📂 tests/                       # 测试
    ├── __init__.py
    ├── test_skills.py              # 技能单元测试
    ├── test_agent.py               # Agent测试
    ├── test_viewport.py            # 坐标系统测试
    └── fixtures/                   # 测试数据
        └── sample_charts/
```

---

## 🎯 核心概念

### 1. Vision-First（视觉优先）

**理念**：Agent主要通过视觉（VLM）理解图表，而非直接读取DOM

**实现**：
- Agent的输入：截图 + 可选的DOM提示
- Agent的输出：基于视觉的操作描述
- DOM探针仅作为辅助信息，不参与决策

**示例**：
```python
# ❌ 旧方式：直接读取DOM
dom_data = probe.get_all_elements()
red_dots = [e for e in dom_data if e['color'] == 'red']
execute_brush(red_dots[0]['bbox'])

# ✅ 新方式：视觉推理
screenshot = capture_screen()
understanding = agent.perceive(screenshot, dom_hint="散点图，约150个点")
decision = agent.reason(understanding, goal="刷选红点")
# decision = {"skill": "vision_brush", "region_2d": [200, 300, 500, 600]}
```

### 2. Skill-Based（技能驱动）

**理念**：所有操作封装为标准化的Skills，Agent通过选择和组合Skills完成任务

**Skill接口**：
```python
class Skill(Protocol):
    name: str                    # 技能名称
    description: str             # 给VLM看的描述
    parameters_schema: Dict      # JSON Schema格式
    def execute(browser, params) -> Result
```

**技能分类**：
- **Core Skills**（核心技能）：手写的、稳定的基座技能
  - `vision_brush`: 视觉框选
  - `click`: 点击
  - `scroll`: 滚动
  - `analyze`: 分析

- **Generated Skills**（生成技能）：Agent自己编写的技能
  - 存放在 `src/skills/generated/`
  - 支持热加载（无需重启）
  - 可自我修正（执行失败后重写）

### 3. Self-Evolving（自进化）

**理念**：Agent可以自己编写代码扩展技能库

**进化流程**：
```
用户需求 → Agent发现缺少技能 → 编写代码 → 注册到Registry → 测试 → 修正 → 永久保存
```

**关键机制**：
- **动态加载**：`registry.reload_generated_skills()`
- **自我修正**：执行失败 → 读取错误 → 重写代码 → 覆盖文件
- **经验沉淀**：成功的技能记录到 `storage/experience.json`

### 4. 标准化坐标系统

**理念**：使用0-1000标准化坐标，与屏幕分辨率无关

**优势**：
- 提高泛化能力（跨设备）
- 方便VLM理解和生成
- 便于调试和测试

**转换**：
```python
from src.core.viewport import norm_to_pixel, pixel_to_norm

# 标准化坐标 → 像素坐标
x_pixel, y_pixel = norm_to_pixel(500, 500)  # 屏幕中心

# 像素坐标 → 标准化坐标
x_norm, y_norm = pixel_to_norm(960, 540)  # → (500, 500)
```

---

## 🛠️ 开发环境设置

### Python版本管理（推荐使用pyenv）

```bash
# 安装pyenv（Linux/Mac）
curl https://pyenv.run | bash

# Windows使用pyenv-win
# https://github.com/pyenv-win/pyenv-win

# 安装Python 3.9
pyenv install 3.9.18

# 设置项目Python版本
cd newAgent
pyenv local 3.9.18

# 验证
python --version  # 应显示 Python 3.9.18
```

### 虚拟环境

```bash
# 创建虚拟环境
python -m venv venv

# 激活虚拟环境
# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate

# 验证
which python  # 应指向 venv/bin/python
```

### IDE配置

**推荐IDE**：VSCode 或 PyCharm

**VSCode配置**（`.vscode/settings.json`）：
```json
{
    "python.defaultInterpreterPath": "${workspaceFolder}/venv/bin/python",
    "python.linting.enabled": true,
    "python.linting.pylintEnabled": true,
    "python.formatting.provider": "black",
    "editor.formatOnSave": true,
    "python.testing.pytestEnabled": true
}
```

**PyCharm配置**：
1. File → Settings → Project → Python Interpreter
2. 选择 `venv/bin/python`
3. 启用 pytest 作为测试框架

---

## 📝 常用命令

### 开发命令

```bash
# 启动主程序
python main.py

# 运行特定模式
python main.py --mode explore    # 探索模式
python main.py --mode deploy     # 部署模式

# 重新加载技能库（热加载）
python -c "from src.skills.registry import SkillRegistry; r = SkillRegistry(); r.reload_generated_skills()"

# 查看已注册的技能
python -c "from src.skills.registry import SkillRegistry; r = SkillRegistry(); print(r.list_all())"
```

### 测试命令

```bash
# 运行所有测试
pytest tests/ -v

# 运行特定测试文件
pytest tests/test_skills.py -v

# 运行特定测试函数
pytest tests/test_skills.py::test_vision_brush -v

# 查看测试覆盖率
pytest tests/ --cov=src --cov-report=html

# 查看覆盖率报告
open htmlcov/index.html  # Mac
start htmlcov/index.html  # Windows
```

### 日志命令

```bash
# 查看实时日志
tail -f logs/app.log

# 查看最近100行日志
tail -n 100 logs/app.log

# 搜索错误日志
grep "ERROR" logs/app.log

# 清理旧日志
rm logs/app.log
rm -rf logs/screenshots/*
```

### Git命令

```bash
# 查看状态
git status

# 添加文件
git add src/skills/generated/new_skill.py

# 提交（注意：generated/目录应该被忽略）
git commit -m "feat: add new core skill"

# 推送
git push origin main

# 创建功能分支
git checkout -b feature/new-skill

# 合并分支
git checkout main
git merge feature/new-skill
```

### 清理命令

```bash
# 清理Python缓存
find . -type d -name "__pycache__" -exec rm -rf {} +
find . -type f -name "*.pyc" -delete

# 清理日志
rm -rf logs/*.log
rm -rf logs/screenshots/*

# 清理生成的技能（谨慎使用）
rm -rf src/skills/generated/*.py

# 重置经验库（谨慎使用）
rm storage/experience.json
```

---

## 🔧 核心模块详解

### SkillRegistry（技能注册表）

**位置**：`src/skills/registry.py`

**职责**：
- 管理所有技能的注册和检索
- 支持动态加载生成的技能
- 提供技能搜索和过滤功能

**核心代码**：
```python
# src/skills/registry.py
from typing import Dict, List, Optional, Protocol
import importlib
import os
import sys
from pathlib import Path

class Skill(Protocol):
    """技能接口定义"""
    name: str
    description: str
    parameters_schema: Dict

    def execute(self, browser, params: Dict) -> Dict:
        """执行技能

        Args:
            browser: BrowserManager实例
            params: 参数字典

        Returns:
            {"success": bool, "result": Any, "error": Optional[str]}
        """
        ...

class SkillRegistry:
    """技能注册表（单例）"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._skills = {}
            cls._instance._load_core_skills()
        return cls._instance

    def _load_core_skills(self):
        """加载核心技能（只读）"""
        from src.skills.core import vision_basic, navigation, analysis

        for module in [vision_basic, navigation, analysis]:
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if hasattr(attr, 'name') and hasattr(attr, 'execute'):
                    self.register(attr)

    def register(self, skill: Skill):
        """注册技能"""
        self._skills[skill.name] = skill
        print(f"[Registry] Registered skill: {skill.name}")

    def get(self, name: str) -> Optional[Skill]:
        """获取技能"""
        return self._skills.get(name)

    def list_all(self) -> List[str]:
        """列出所有技能名称"""
        return list(self._skills.keys())

    def reload_generated_skills(self):
        """热加载生成的技能"""
        generated_dir = Path(__file__).parent / "generated"
        if not generated_dir.exists():
            return

        for py_file in generated_dir.glob("*.py"):
            if py_file.name.startswith("_"):
                continue

            module_name = f"src.skills.generated.{py_file.stem}"
            try:
                # 重新加载模块
                if module_name in sys.modules:
                    importlib.reload(sys.modules[module_name])
                else:
                    importlib.import_module(module_name)

                # 注册技能
                module = sys.modules[module_name]
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if hasattr(attr, 'name') and hasattr(attr, 'execute'):
                        self.register(attr)

            except Exception as e:
                print(f"[Registry] Failed to load {py_file.name}: {e}")

    def search(self, query: str, top_k: int = 5) -> List[Skill]:
        """基于描述搜索技能（简单版本，可扩展为RAG）"""
        results = []
        query_lower = query.lower()

        for skill in self._skills.values():
            if query_lower in skill.description.lower():
                results.append(skill)

        return results[:top_k]
```

### Viewport（坐标映射系统）

**位置**：`src/core/viewport.py`

**职责**：
- 管理标准化坐标（0-1000）与像素坐标的转换
- 支持多分辨率适配
- 提供坐标验证功能

**核心代码**：
```python
# src/core/viewport.py
from typing import Tuple, List
import yaml

class Viewport:
    """坐标映射系统（单例）"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_config()
        return cls._instance

    def _load_config(self):
        """加载配置"""
        with open("config/settings.yaml", "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        self.width = config["browser"]["viewport"]["width"]
        self.height = config["browser"]["viewport"]["height"]
        self.norm_max = 1000  # 标准化坐标最大值

    def norm_to_pixel(self, x_norm: float, y_norm: float) -> Tuple[int, int]:
        """标准化坐标 → 像素坐标

        Args:
            x_norm: 0-1000
            y_norm: 0-1000

        Returns:
            (x_pixel, y_pixel)
        """
        x_pixel = int(x_norm * self.width / self.norm_max)
        y_pixel = int(y_norm * self.height / self.norm_max)
        return x_pixel, y_pixel

    def pixel_to_norm(self, x_pixel: int, y_pixel: int) -> Tuple[float, float]:
        """像素坐标 → 标准化坐标

        Args:
            x_pixel: 像素x
            y_pixel: 像素y

        Returns:
            (x_norm, y_norm)
        """
        x_norm = x_pixel * self.norm_max / self.width
        y_norm = y_pixel * self.norm_max / self.height
        return x_norm, y_norm

    def validate_norm(self, x: float, y: float) -> bool:
        """验证标准化坐标是否合法"""
        return 0 <= x <= self.norm_max and 0 <= y <= self.norm_max

    def region_norm_to_pixel(self, region: List[float]) -> List[int]:
        """区域坐标转换 [x1, y1, x2, y2]"""
        x1, y1 = self.norm_to_pixel(region[0], region[1])
        x2, y2 = self.norm_to_pixel(region[2], region[3])
        return [x1, y1, x2, y2]
```

### Agent Planner（智能体决策器）

**位置**：`src/agent/planner.py`

**职责**：
- 与VLM交互，进行视觉理解和推理
- 根据任务目标选择合适的技能
- 生成技能执行参数

**核心代码**：
```python
# src/agent/planner.py
from typing import Dict, List, Optional
from src.utils.vlm_client import VLMClient
from src.skills.registry import SkillRegistry
from src.agent.memory import Memory
import yaml

class AgentPlanner:
    """智能体决策器"""

    def __init__(self):
        self.vlm = VLMClient()
        self.registry = SkillRegistry()
        self.memory = Memory()

        # 加载prompts
        with open("config/prompts.yaml", "r", encoding="utf-8") as f:
            self.prompts = yaml.safe_load(f)

    def perceive(self, screenshot_path: str, dom_hint: Optional[str] = None) -> str:
        """视觉感知阶段

        Args:
            screenshot_path: 截图路径
            dom_hint: 可选的DOM提示信息

        Returns:
            视觉理解结果（文本描述）
        """
        prompt = self.prompts["perception_prompt"]
        if dom_hint:
            prompt += f"\n\n[DOM Hint]: {dom_hint}"

        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}],
            images=[screenshot_path]
        )

        return response

    def reason(self, understanding: str, goal: str) -> Dict:
        """推理决策阶段

        Args:
            understanding: 视觉理解结果
            goal: 任务目标

        Returns:
            决策结果 {"skill": str, "params": Dict, "reasoning": str}
        """
        # 获取可用技能列表
        available_skills = self.registry.list_all()
        skills_desc = "\n".join([
            f"- {name}: {self.registry.get(name).description}"
            for name in available_skills
        ])

        # 构建推理prompt
        prompt = self.prompts["reasoning_prompt"].format(
            understanding=understanding,
            goal=goal,
            skills=skills_desc
        )

        # 调用VLM推理
        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}],
            response_format="json"
        )

        return response

    def plan(self, task: str, context: Optional[Dict] = None) -> List[Dict]:
        """规划阶段（多步任务）

        Args:
            task: 任务描述
            context: 上下文信息

        Returns:
            步骤列表 [{"step": int, "skill": str, "params": Dict}, ...]
        """
        # 获取历史经验
        similar_cases = self.memory.retrieve(task, top_k=3)

        # 构建规划prompt
        prompt = self.prompts["planning_prompt"].format(
            task=task,
            context=context or {},
            experience=similar_cases
        )

        response = self.vlm.chat(
            messages=[{"role": "user", "content": prompt}],
            response_format="json"
        )

        return response["steps"]

    def execute_step(self, browser, step: Dict) -> Dict:
        """执行单个步骤

        Args:
            browser: BrowserManager实例
            step: 步骤信息

        Returns:
            执行结果
        """
        skill_name = step["skill"]
        params = step["params"]

        # 获取技能
        skill = self.registry.get(skill_name)
        if not skill:
            return {"success": False, "error": f"Skill not found: {skill_name}"}

        # 执行技能
        result = skill.execute(browser, params)

        # 记录到记忆
        self.memory.add_experience(
            skill=skill_name,
            params=params,
            result=result
        )

        return result
```

---

## 📐 代码风格指南

### Python代码规范

**遵循PEP 8**，使用`black`格式化工具

**命名规范**：
- 类名：`PascalCase`（如 `SkillRegistry`）
- 函数/变量：`snake_case`（如 `execute_skill`）
- 常量：`UPPER_SNAKE_CASE`（如 `MAX_RETRIES`）
- 私有成员：`_leading_underscore`（如 `_load_config`）

**类型注解**：
```python
# ✅ 推荐
def execute(self, browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
    pass

# ❌ 不推荐
def execute(self, browser, params):
    pass
```

**文档字符串**：
```python
def vision_brush(browser, region: List[float]) -> Dict:
    """视觉框选技能

    Args:
        browser: BrowserManager实例
        region: 标准化坐标区域 [x1, y1, x2, y2]

    Returns:
        {"success": bool, "selected_count": int, "error": Optional[str]}

    Raises:
        ValueError: 当坐标超出范围时

    Example:
        >>> result = vision_brush(browser, [200, 300, 500, 600])
        >>> print(result["selected_count"])
        42
    """
    pass
```

**错误处理**：
```python
# ✅ 推荐：具体的异常类型
try:
    skill.execute(browser, params)
except ValueError as e:
    logger.error(f"Invalid parameters: {e}")
except ConnectionError as e:
    logger.error(f"Browser connection lost: {e}")

# ❌ 不推荐：捕获所有异常
try:
    skill.execute(browser, params)
except Exception as e:
    pass
```

### 技能编写规范

**标准模板**：
```python
# src/skills/core/example.py
from typing import Dict, Any
from src.core.browser_manager import BrowserManager
from src.core.viewport import Viewport

class ExampleSkill:
    """示例技能"""

    name = "example_skill"
    description = "这是一个示例技能，用于演示标准格式"

    parameters_schema = {
        "type": "object",
        "properties": {
            "param1": {"type": "string", "description": "参数1说明"},
            "param2": {"type": "number", "description": "参数2说明"}
        },
        "required": ["param1"]
    }

    @staticmethod
    def execute(browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行技能

        Args:
            browser: 浏览器管理器
            params: 参数字典

        Returns:
            {"success": bool, "result": Any, "error": Optional[str]}
        """
        try:
            # 1. 参数验证
            if "param1" not in params:
                return {"success": False, "error": "Missing param1"}

            # 2. 执行逻辑
            result = do_something(params["param1"])

            # 3. 返回结果
            return {
                "success": True,
                "result": result,
                "error": None
            }

        except Exception as e:
            return {
                "success": False,
                "result": None,
                "error": str(e)
            }

# 导出技能实例
example_skill = ExampleSkill()
```

---

## 🧪 测试说明

### 测试结构

```
tests/
├── test_skills.py          # 技能单元测试
├── test_agent.py           # Agent集成测试
├── test_viewport.py        # 坐标系统测试
└── fixtures/               # 测试数据
    └── sample_charts/
        ├── scatter.html
        └── bar.html
```

### 编写测试

**技能测试示例**：
```python
# tests/test_skills.py
import pytest
from src.skills.core.vision_basic import vision_brush
from src.core.browser_manager import BrowserManager

@pytest.fixture
def browser():
    """浏览器fixture"""
    manager = BrowserManager()
    manager.start()
    yield manager
    manager.close()

def test_vision_brush_success(browser):
    """测试视觉框选成功场景"""
    # 加载测试页面
    browser.goto("file://tests/fixtures/sample_charts/scatter.html")

    # 执行技能
    result = vision_brush.execute(browser, {
        "region": [200, 300, 500, 600]
    })

    # 断言
    assert result["success"] is True
    assert result["selected_count"] > 0

def test_vision_brush_invalid_region(browser):
    """测试无效坐标"""
    result = vision_brush.execute(browser, {
        "region": [1200, 300, 500, 600]  # 超出范围
    })

    assert result["success"] is False
    assert "out of range" in result["error"].lower()
```

### 运行测试

```bash
# 运行所有测试
pytest tests/ -v

# 运行特定测试
pytest tests/test_skills.py::test_vision_brush_success -v

# 查看覆盖率
pytest tests/ --cov=src --cov-report=term-missing
```

---

## 📚 代码库规范

### Git工作流

**分支策略**：
- `main`: 稳定版本
- `develop`: 开发分支
- `feature/*`: 功能分支
- `fix/*`: 修复分支

**提交规范**（Conventional Commits）：
```bash
# 格式：<type>(<scope>): <subject>

# 类型
feat: 新功能
fix: 修复bug
docs: 文档更新
style: 代码格式（不影响功能）
refactor: 重构
test: 测试相关
chore: 构建/工具链

# 示例
git commit -m "feat(skills): add vision_brush skill"
git commit -m "fix(viewport): correct coordinate conversion"
git commit -m "docs(readme): update installation guide"
```

### 代码审查清单

**提交前检查**：
- [ ] 代码通过所有测试
- [ ] 添加了必要的测试
- [ ] 更新了相关文档
- [ ] 遵循代码风格规范
- [ ] 没有遗留的调试代码（print, console.log）
- [ ] 没有硬编码的敏感信息

### 文件组织原则

**核心技能（core/）**：
- 只读，不应频繁修改
- 经过充分测试
- 有完整的文档

**生成技能（generated/）**：
- Agent自动生成
- 可能不稳定
- 不纳入版本控制（添加到.gitignore）

---

## 🔑 关键技术点

### 1. RAG（检索增强生成）

**应用场景**：从大量技能中检索最相关的技能

**实现方案**：
```python
# src/agent/tool_retrieval.py
from sentence_transformers import SentenceTransformer
import numpy as np
from typing import List

class ToolRetrieval:
    """基于向量相似度的技能检索"""

    def __init__(self):
        self.model = SentenceTransformer('all-MiniLM-L6-v2')
        self.skill_embeddings = {}

    def index_skills(self, skills: List):
        """为技能建立索引"""
        for skill in skills:
            embedding = self.model.encode(skill.description)
            self.skill_embeddings[skill.name] = embedding

    def retrieve(self, query: str, top_k: int = 5) -> List[str]:
        """检索最相关的技能"""
        query_embedding = self.model.encode(query)

        similarities = {}
        for name, embedding in self.skill_embeddings.items():
            sim = np.dot(query_embedding, embedding)
            similarities[name] = sim

        # 排序并返回top_k
        sorted_skills = sorted(similarities.items(), key=lambda x: x[1], reverse=True)
        return [name for name, _ in sorted_skills[:top_k]]
```

### 2. 热加载（Hot Reload）

**目的**：无需重启即可加载新技能

**实现**：
```python
# src/skills/registry.py
import importlib
import sys

def reload_generated_skills(self):
    """热加载生成的技能"""
    for py_file in Path("src/skills/generated").glob("*.py"):
        module_name = f"src.skills.generated.{py_file.stem}"

        # 重新加载模块
        if module_name in sys.modules:
            importlib.reload(sys.modules[module_name])
        else:
            importlib.import_module(module_name)
```

### 3. 自我修正（Self-Correction）

**流程**：
```
执行技能 → 失败 → 读取错误 → 分析原因 → 重写代码 → 覆盖文件 → 重新加载 → 再次执行
```

**实现**：
```python
# src/agent/planner.py
def self_correct(self, skill_name: str, error: str, code: str) -> str:
    """自我修正技能代码

    Args:
        skill_name: 技能名称
        error: 错误信息
        code: 原始代码

    Returns:
        修正后的代码
    """
    prompt = f"""
    The skill '{skill_name}' failed with error:
    {error}

    Original code:
    {code}

    Please fix the code and return the corrected version.
    """

    corrected_code = self.vlm.chat(
        messages=[{"role": "user", "content": prompt}]
    )

    # 保存修正后的代码
    file_path = f"src/skills/generated/{skill_name}.py"
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(corrected_code)

    # 重新加载
    self.registry.reload_generated_skills()

    return corrected_code
```

### 4. Reflexion记忆机制

**目的**：从历史经验中学习

**数据结构**：
```json
{
  "task_id": "brush_red_dots_001",
  "timestamp": "2024-01-15T10:30:00",
  "scenario": "scatter plot with 150 points",
  "goal": "select all red dots",
  "action": {
    "skill": "vision_brush",
    "params": {"region": [200, 300, 500, 600]}
  },
  "result": {
    "success": true,
    "selected_count": 42
  },
  "feedback": "Successfully selected red dots in the upper-left quadrant"
}
```

**检索**：
```python
# src/agent/memory.py
def retrieve(self, query: str, top_k: int = 3) -> List[Dict]:
    """检索相似的历史经验"""
    # 使用向量相似度或关键词匹配
    pass
```

---

## ⚠️ 故障排查

### 常见问题

**1. Playwright浏览器启动失败**
```bash
# 症状
Error: Executable doesn't exist at /path/to/chromium

# 解决
playwright install chromium
```

**2. 坐标转换错误**
```python
# 症状
点击位置不准确

# 检查
from src.core.viewport import Viewport
vp = Viewport()
print(vp.width, vp.height)  # 确认分辨率配置正确
```

**3. 技能加载失败**
```bash
# 症状
[Registry] Failed to load skill_name.py: ModuleNotFoundError

# 解决
# 检查文件是否存在
ls src/skills/generated/skill_name.py

# 检查语法错误
python -m py_compile src/skills/generated/skill_name.py
```

**4. VLM API调用失败**
```bash
# 症状
ConnectionError: API request failed

# 检查
# 1. 验证API Key
cat .env | grep API_KEY

# 2. 测试网络连接
curl https://api.anthropic.com/v1/messages

# 3. 查看日志
tail -f logs/app.log | grep "VLM"
```

### 调试技巧

**1. 启用详细日志**
```python
# src/utils/logger.py
import logging
logging.basicConfig(level=logging.DEBUG)
```

**2. 保存中间截图**
```python
# 在技能执行前后截图
browser.screenshot(f"logs/screenshots/before_{skill_name}.png")
result = skill.execute(browser, params)
browser.screenshot(f"logs/screenshots/after_{skill_name}.png")
```

**3. 使用断点调试**
```python
# 在关键位置添加断点
import pdb; pdb.set_trace()
```

**4. 验证技能参数**
```python
# 使用jsonschema验证
from jsonschema import validate

validate(instance=params, schema=skill.parameters_schema)
```

### 性能优化

**1. 减少截图次数**
- 只在必要时截图
- 复用截图结果

**2. 缓存VLM响应**
- 对相同输入缓存结果
- 设置合理的过期时间

**3. 并行执行独立任务**
```python
import asyncio

async def execute_parallel(tasks):
    results = await asyncio.gather(*[execute_task(t) for t in tasks])
    return results
```

### 安全注意事项

**1. 不要提交敏感信息**
```bash
# .gitignore
.env
logs/
storage/experience.json
src/skills/generated/
```

**2. 验证Agent生成的代码**
```python
# 在执行前检查危险操作
dangerous_keywords = ["os.system", "subprocess", "eval", "exec"]
if any(kw in generated_code for kw in dangerous_keywords):
    raise SecurityError("Generated code contains dangerous operations")
```

**3. 限制文件访问权限**
```python
# 只允许写入generated/目录
allowed_dir = Path("src/skills/generated")
if not file_path.resolve().is_relative_to(allowed_dir):
    raise PermissionError("Cannot write outside generated/ directory")
```

---

## 📞 获取帮助

**文档**：
- 本README
- 代码内的docstrings
- `docs/`目录（如果有）

**社区**：
- GitHub Issues: 报告bug或提问
- Discussions: 讨论新功能或最佳实践

**联系方式**：
- Email: your-email@example.com
- Discord: your-discord-server

---

## 📄 许可证

MIT License

---

**最后更新**: 2026-02-01

**版本**: v5.0.0
