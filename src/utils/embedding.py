"""
向量化工具模块
用于技能检索的RAG功能
"""
from typing import List, Dict, Tuple
from pathlib import Path
import json

import numpy as np

from newAgent.src.utils.logger import logger

try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # pragma: no cover - optional dependency
    SentenceTransformer = None


class EmbeddingModel:
    """向量化模型（单例）"""

    _instance = None
    _model = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance

    def _initialize(self):
        """初始化embedding模型"""
        if SentenceTransformer is None:
            logger.warning("sentence-transformers is not installed; embedding features disabled")
            self._model = None
            return

        try:
            self._model = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("Embedding model loaded: all-MiniLM-L6-v2")
        except Exception as e:
            logger.error(f"Failed to load embedding model: {e}")
            self._model = None

    def encode(self, text: str) -> np.ndarray:
        """文本向量化"""
        if self._model is None:
            raise RuntimeError("Embedding model not initialized")
        return self._model.encode(text)

    def encode_batch(self, texts: List[str]) -> np.ndarray:
        """批量文本向量化"""
        if self._model is None:
            raise RuntimeError("Embedding model not initialized")
        return self._model.encode(texts)

    def similarity(self, embedding1: np.ndarray, embedding2: np.ndarray) -> float:
        """计算余弦相似度"""
        return float(np.dot(embedding1, embedding2) /
                    (np.linalg.norm(embedding1) * np.linalg.norm(embedding2)))


class SkillEmbeddingIndex:
    """技能向量索引"""

    def __init__(self, storage_path: str = "storage/skill_embeddings.json"):
        self.storage_path = Path(storage_path)
        self.embeddings: Dict[str, np.ndarray] = {}
        self.model = EmbeddingModel()
        self._load()

    def _load(self):
        """加载索引"""
        if self.storage_path.exists():
            try:
                with open(self.storage_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for name, emb_list in data.items():
                        self.embeddings[name] = np.array(emb_list)
                logger.info(f"Loaded {len(self.embeddings)} skill embeddings")
            except Exception as e:
                logger.error(f"Failed to load embeddings: {e}")

    def _save(self):
        """保存索引"""
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        data = {name: emb.tolist() for name, emb in self.embeddings.items()}
        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def index_skill(self, skill_name: str, description: str):
        """为技能建立索引"""
        embedding = self.model.encode(description)
        self.embeddings[skill_name] = embedding
        self._save()
        logger.debug(f"Indexed skill: {skill_name}")

    def search(self, query: str, top_k: int = 5) -> List[Tuple[str, float]]:
        """检索最相关的技能"""
        if not self.embeddings:
            return []

        query_embedding = self.model.encode(query)
        similarities = []

        for name, embedding in self.embeddings.items():
            sim = self.model.similarity(query_embedding, embedding)
            similarities.append((name, sim))

        similarities.sort(key=lambda x: x[1], reverse=True)
        return similarities[:top_k]
