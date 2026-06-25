"""
技能注册表
管理所有技能的注册和检索
"""
from typing import Dict, List, Optional
import importlib
import sys
from pathlib import Path

from newAgent.src.skills.base import Skill
from newAgent.src.utils.logger import logger


class SkillRegistry:
    """技能注册表（单例）"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._skills: Dict[str, Skill] = {}
            cls._instance._load_core_skills()
        return cls._instance

    def _load_core_skills(self):
        """加载核心技能（只读）"""
        try:
            from newAgent.src.skills.core import (
                vision_basic,
                navigation,
                analysis,
                perceive_enhanced,
                vision_analyze,
                locate_region,
                vision_locate_full,
                vision_locate_subgraph,
                vision_locate_with_hint,
                code_inspect,
                code_fix,
                skill_reload
            )

            for module in [
                vision_basic,
                navigation,
                analysis,
                perceive_enhanced,
                vision_analyze,
                locate_region,
                vision_locate_full,
                vision_locate_subgraph,
                vision_locate_with_hint,
                code_inspect,
                code_fix,
                skill_reload
            ]:
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if (
                        hasattr(attr, "name")
                        and hasattr(attr, "execute")
                        and not attr_name.startswith("_")
                    ):
                        self.register(attr)

            logger.info(f"Loaded {len(self._skills)} core skills")
        except Exception as e:
            logger.error(f"Failed to load core skills: {e}", exc_info=True)

    def register(self, skill: Skill):
        """注册技能

        Args:
            skill: 技能实例
        """
        self._skills[skill.name] = skill
        logger.debug(f"Registered skill: {skill.name}")

    def unregister(self, skill_name: str):
        """注销技能

        Args:
            skill_name: 技能名称
        """
        if skill_name in self._skills:
            del self._skills[skill_name]
            logger.debug(f"Unregistered skill: {skill_name}")

    def get(self, name: str) -> Optional[Skill]:
        """获取技能

        Args:
            name: 技能名称

        Returns:
            技能实例或None
        """
        return self._skills.get(name)

    def list_all(self) -> List[str]:
        """列出所有技能名称

        Returns:
            技能名称列表
        """
        return list(self._skills.keys())

    def get_all_descriptions(self) -> Dict[str, str]:
        """获取所有技能的描述

        Returns:
            {技能名: 描述}
        """
        return {name: skill.description for name, skill in self._skills.items()}

    def reload_generated_skills(self):
        """热加载生成的技能"""
        generated_dir = Path("src/skills/generated")
        if not generated_dir.exists():
            logger.warning("Generated skills directory not found")
            return

        loaded_count = 0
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
                    if (
                        hasattr(attr, "name")
                        and hasattr(attr, "execute")
                        and not attr_name.startswith("_")
                    ):
                        self.register(attr)
                        loaded_count += 1

            except Exception as e:
                logger.error(f"Failed to load {py_file.name}: {e}")

        logger.info(f"Reloaded {loaded_count} generated skills")

    def search(self, query: str, top_k: int = 5) -> List[Skill]:
        """基于描述搜索技能（简单版本）

        Args:
            query: 查询字符串
            top_k: 返回数量

        Returns:
            技能列表
        """
        results = []
        query_lower = query.lower()

        for skill in self._skills.values():
            if query_lower in skill.description.lower():
                results.append(skill)

        return results[:top_k]

    def get_skill_info(self, skill_name: str) -> Optional[Dict]:
        """获取技能详细信息

        Args:
            skill_name: 技能名称

        Returns:
            技能信息字典
        """
        skill = self.get(skill_name)
        if not skill:
            return None

        return {
            "name": skill.name,
            "description": skill.description,
            "parameters_schema": skill.parameters_schema,
        }


# 全局实例
registry = SkillRegistry()
