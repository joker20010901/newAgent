"""
记忆管理模块
实现Reflexion记忆机制
"""
from typing import Dict, List, Optional
import json
from pathlib import Path
from datetime import datetime
from newAgent.src.utils.logger import logger
from newAgent.src.utils.embedding import EmbeddingModel


class Memory:
    """记忆管理器"""

    def __init__(self, storage_path: str = "storage/experience.json"):
        """初始化记忆管理器

        Args:
            storage_path: 存储路径
        """
        self.storage_path = Path(storage_path)
        self.experiences: List[Dict] = []
        self.embedding_model = EmbeddingModel()
        self._load()

    def _load(self):
        """加载记忆"""
        if self.storage_path.exists():
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    self.experiences = json.load(f)
                logger.info(f"Loaded {len(self.experiences)} experiences")
            except Exception as e:
                logger.error(f"Failed to load experiences: {e}")
                self.experiences = []
        else:
            self.experiences = []

    def _save(self):
        """保存记忆"""
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(self.experiences, f, ensure_ascii=False, indent=2)
            logger.debug(f"Saved {len(self.experiences)} experiences")
        except Exception as e:
            logger.error(f"Failed to save experiences: {e}")

    def add_experience(
        self,
        task_id: str,
        scenario: str,
        goal: str,
        action: Dict,
        result: Dict,
        feedback: str,
    ):
        """添加经验

        Args:
            task_id: 任务ID
            scenario: 场景描述
            goal: 目标
            action: 执行的动作
            result: 执行结果
            feedback: 反馈信息
        """
        experience = {
            "task_id": task_id,
            "timestamp": datetime.now().isoformat(),
            "scenario": scenario,
            "goal": goal,
            "action": action,
            "result": result,
            "feedback": feedback,
            "success": result.get("success", False),
        }

        self.experiences.append(experience)
        self._save()

        logger.info(f"Added experience: {task_id}")

    def retrieve(self, query: str, top_k: int = 3) -> List[Dict]:
        """检索相似的历史经验

        Args:
            query: 查询字符串
            top_k: 返回数量

        Returns:
            经验列表
        """
        if not self.experiences:
            return []

        try:
            # 使用向量相似度检索
            query_embedding = self.embedding_model.encode(query)

            similarities = []
            for exp in self.experiences:
                # 组合场景和目标作为检索文本
                text = f"{exp['scenario']} {exp['goal']}"
                exp_embedding = self.embedding_model.encode(text)
                sim = self.embedding_model.similarity(query_embedding, exp_embedding)
                similarities.append((exp, sim))

            # 排序并返回top_k
            similarities.sort(key=lambda x: x[1], reverse=True)
            return [exp for exp, _ in similarities[:top_k]]

        except Exception as e:
            logger.error(f"Failed to retrieve experiences: {e}")
            # 降级为关键词匹配
            return self._keyword_search(query, top_k)

    def _keyword_search(self, query: str, top_k: int = 3) -> List[Dict]:
        """关键词搜索（降级方案）

        Args:
            query: 查询字符串
            top_k: 返回数量

        Returns:
            经验列表
        """
        query_lower = query.lower()
        results = []

        for exp in self.experiences:
            text = f"{exp['scenario']} {exp['goal']}".lower()
            if query_lower in text:
                results.append(exp)

        return results[:top_k]

    def get_success_rate(self, skill_name: str) -> float:
        """获取技能的成功率

        Args:
            skill_name: 技能名称

        Returns:
            成功率 (0-1)
        """
        skill_exps = [
            exp
            for exp in self.experiences
            if exp["action"].get("skill") == skill_name
        ]

        if not skill_exps:
            return 0.0

        success_count = sum(1 for exp in skill_exps if exp["success"])
        return success_count / len(skill_exps)

    def get_recent_experiences(self, limit: int = 10) -> List[Dict]:
        """获取最近的经验

        Args:
            limit: 数量限制

        Returns:
            经验列表
        """
        return self.experiences[-limit:]

    def clear(self):
        """清空记忆"""
        self.experiences = []
        self._save()
        logger.info("Memory cleared")


# 全局实例
memory = Memory()
