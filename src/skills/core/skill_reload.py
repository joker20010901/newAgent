"""
技能重载技能
让 Agent 能够重新加载修改后的技能
"""
from typing import Dict, Any
import importlib
import sys
from pathlib import Path
from newAgent.src.utils.logger import logger


class SkillReloadSkill:
    """技能重载技能 - 重新加载修改后的技能"""

    name = "skill_reload"
    description = "技能重载：重新加载指定的技能模块，使代码修改生效。适合在修复代码后重新加载技能，无需重启整个程序。"

    parameters_schema = {
        "type": "object",
        "properties": {
            "skill_name": {
                "type": "string",
                "description": "要重载的技能名称（如 'vision_locate_subgraph'）",
            },
        },
        "required": ["skill_name"],
    }

    @staticmethod
    def execute(browser, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行技能重载

        Args:
            browser: 浏览器管理器（未使用）
            params: {"skill_name": str}

        Returns:
            执行结果，包含重载信息
        """
        try:
            skill_name = params.get("skill_name", "")

            if not skill_name:
                return {"success": False, "result": None, "error": "Missing skill_name"}

            logger.info(f"Skill reload: skill='{skill_name}'")

            # 延迟导入 registry，避免循环依赖
            from newAgent.src.skills.registry import registry

            # 1. 构建模块名
            module_name = f"newAgent.src.skills.core.{skill_name}"

            # 2. 检查模块是否已加载
            if module_name not in sys.modules:
                logger.warning(f"Module {module_name} not loaded yet, importing...")
                try:
                    module = importlib.import_module(module_name)
                except Exception as e:
                    return {
                        "success": False,
                        "result": None,
                        "error": f"Failed to import module: {e}"
                    }
            else:
                # 3. 重新加载模块
                logger.info(f"Reloading module: {module_name}")
                try:
                    module = importlib.reload(sys.modules[module_name])
                except Exception as e:
                    return {
                        "success": False,
                        "result": None,
                        "error": f"Failed to reload module: {e}"
                    }

            # 4. 重新注册技能
            logger.info(f"Re-registering skill from module: {module_name}")
            registered_count = 0

            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if (
                    hasattr(attr, "name")
                    and hasattr(attr, "execute")
                    and not attr_name.startswith("_")
                ):
                    # 先注销旧的技能（如果存在）
                    if hasattr(attr, "name"):
                        old_skill_name = attr.name
                        registry.unregister(old_skill_name)
                        logger.info(f"Unregistered old skill: {old_skill_name}")

                    # 注册新的技能
                    registry.register(attr)
                    registered_count += 1
                    logger.info(f"Registered skill: {attr.name}")

            if registered_count == 0:
                return {
                    "success": False,
                    "result": None,
                    "error": "No skills found in module"
                }

            logger.info(f"Successfully reloaded {registered_count} skill(s)")

            return {
                "success": True,
                "result": {
                    "module_name": module_name,
                    "skills_reloaded": registered_count,
                    "message": f"Successfully reloaded {registered_count} skill(s)"
                },
                "error": None
            }

        except Exception as e:
            logger.error(f"Skill reload failed: {e}", exc_info=True)
            return {"success": False, "result": None, "error": str(e)}


# 导出实例
skill_reload = SkillReloadSkill()