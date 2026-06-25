"""
技能基类定义
定义Skill接口和协议
"""
from typing import Dict, Any, Protocol
from newAgent.src.core.browser_manager import BrowserManager


class Skill(Protocol):
    """技能接口定义（Protocol）"""

    name: str
    description: str
    parameters_schema: Dict[str, Any]

    def execute(self, browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行技能

        Args:
            browser: BrowserManager实例
            params: 参数字典

        Returns:
            {"success": bool, "result": Any, "error": Optional[str]}
        """
        ...


class BaseSkill:
    """技能基类（可选继承）"""

    name: str = "base_skill"
    description: str = "Base skill class"
    parameters_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {},
        "required": [],
    }

    @staticmethod
    def validate_params(params: Dict[str, Any], schema: Dict[str, Any]) -> bool:
        """验证参数

        Args:
            params: 参数字典
            schema: JSON Schema

        Returns:
            是否有效
        """
        from jsonschema import validate, ValidationError

        try:
            validate(instance=params, schema=schema)
            return True
        except ValidationError:
            return False

    @classmethod
    def execute(cls, browser: BrowserManager, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行技能（子类需实现）

        Args:
            browser: 浏览器管理器
            params: 参数字典

        Returns:
            {"success": bool, "result": Any, "error": Optional[str]}
        """
        raise NotImplementedError("Subclass must implement execute method")
