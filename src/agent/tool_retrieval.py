"""
工具检索模块
基于RAG的技能检索
"""
from typing import List, Tuple, Dict
from newAgent.src.utils.embedding import SkillEmbeddingIndex
from newAgent.src.skills.registry import registry
from newAgent.src.utils.logger import logger


class ToolRetrieval:
    """工具检索器（基于RAG）"""

    def __init__(self):
        """初始化工具检索器"""
        self.index = SkillEmbeddingIndex()
        self._index_all_skills()

    def _index_all_skills(self):
        """为所有技能建立索引"""
        try:
            skill_names = registry.list_all()
            for name in skill_names:
                skill = registry.get(name)
                if skill:
                    self.index.index_skill(name, skill.description)

            logger.info(f"Indexed {len(skill_names)} skills")
        except Exception as e:
            logger.error(f"Failed to index skills: {e}")

    def retrieve(self, query: str, top_k: int = 5) -> List[Tuple[str, float]]:
        """检索最相关的技能

        Args:
            query: 查询字符串（任务描述）
            top_k: 返回数量

        Returns:
            [(技能名, 相似度分数), ...]
        """
        try:
            results = self.index.search(query, top_k=top_k)
            logger.debug(f"Retrieved {len(results)} skills for query: {query[:50]}")
            return results
        except Exception as e:
            logger.error(f"Retrieval failed: {e}")
            return []

    def get_skill_descriptions(self, skill_names: List[str]) -> Dict[str, str]:
        """获取技能描述

        Args:
            skill_names: 技能名称列表

        Returns:
            {技能名: 描述}
        """
        descriptions = {}
        for name in skill_names:
            skill = registry.get(name)
            if skill:
                descriptions[name] = skill.description
        return descriptions

    def refresh_index(self):
        """刷新索引（重新加载所有技能）"""
        self._index_all_skills()
        logger.info("Skill index refreshed")


# 全局实例
tool_retrieval = ToolRetrieval()
