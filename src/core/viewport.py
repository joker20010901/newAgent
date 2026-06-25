"""
坐标映射系统
管理标准化坐标（0-1000）与像素坐标的转换
"""
from typing import Tuple, List, Optional, Any
import yaml
from pathlib import Path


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
        newagent_dir = Path(__file__).parent.parent.parent
        config_path = newagent_dir / "config" / "settings.yaml"
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)

        self.width = config["browser"]["viewport"]["width"]
        self.height = config["browser"]["viewport"]["height"]
        self.norm_max = config.get("coordinate", {}).get("norm_max", 1000)
        self.runtime_width: Optional[int] = None
        self.runtime_height: Optional[int] = None

    def get_size(self) -> Tuple[int, int]:
        """获取当前有效视口尺寸"""
        if self.runtime_width and self.runtime_height:
            return self.runtime_width, self.runtime_height
        return self.width, self.height

    def set_runtime_size(self, width: int, height: int):
        """设置运行时视口尺寸"""
        if width > 0 and height > 0:
            self.runtime_width = int(width)
            self.runtime_height = int(height)

    def reset_runtime_size(self):
        """清除运行时视口尺寸，回退到配置值"""
        self.runtime_width = None
        self.runtime_height = None

    def sync_from_page(self, page: Any) -> Tuple[int, int]:
        """从 Playwright page 同步运行时视口尺寸"""
        size = getattr(page, "viewport_size", None)
        if isinstance(size, dict):
            width = size.get("width")
            height = size.get("height")
            if width and height:
                self.set_runtime_size(width, height)
                return self.get_size()

        metrics = page.evaluate(
            """
            () => ({
                width: window.innerWidth || document.documentElement.clientWidth || 0,
                height: window.innerHeight || document.documentElement.clientHeight || 0
            })
            """
        )
        self.set_runtime_size(metrics.get("width", 0), metrics.get("height", 0))
        return self.get_size()

    def sync_from_browser(self, browser: Any) -> Tuple[int, int]:
        """从 BrowserManager 同步运行时视口尺寸"""
        page = getattr(browser, "page", None)
        if page is None:
            return self.get_size()
        return self.sync_from_page(page)

    def norm_to_pixel(self, x_norm: float, y_norm: float) -> Tuple[int, int]:
        """标准化坐标 → 像素坐标"""
        width, height = self.get_size()
        x_pixel = int(x_norm * width / self.norm_max)
        y_pixel = int(y_norm * height / self.norm_max)
        return x_pixel, y_pixel

    def pixel_to_norm(self, x_pixel: int, y_pixel: int) -> Tuple[float, float]:
        """像素坐标 → 标准化坐标"""
        width, height = self.get_size()
        x_norm = x_pixel * self.norm_max / width
        y_norm = y_pixel * self.norm_max / height
        return x_norm, y_norm

    def validate_norm(self, x: float, y: float) -> bool:
        """验证标准化坐标是否合法"""
        return 0 <= x <= self.norm_max and 0 <= y <= self.norm_max

    def region_norm_to_pixel(self, region: List[float]) -> List[int]:
        """区域坐标转换 [x1, y1, x2, y2]"""
        x1, y1 = self.norm_to_pixel(region[0], region[1])
        x2, y2 = self.norm_to_pixel(region[2], region[3])
        return [x1, y1, x2, y2]

    def region_pixel_to_norm(self, region: List[int]) -> List[float]:
        """区域坐标转换 [x1, y1, x2, y2]"""
        x1, y1 = self.pixel_to_norm(region[0], region[1])
        x2, y2 = self.pixel_to_norm(region[2], region[3])
        return [x1, y1, x2, y2]


viewport = Viewport()
