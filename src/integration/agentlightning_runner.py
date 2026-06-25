"""Agent Lightning integration runner."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Optional

try:
    from agentlightning import InMemoryLightningStore, LitAgentRunner, OtelTracer, Trainer
    from agentlightning.store.base import LightningStore
    from agentlightning.tracer.base import Tracer
except ImportError:  # pragma: no cover - optional dependency
    InMemoryLightningStore = None  # type: ignore
    LitAgentRunner = None  # type: ignore
    OtelTracer = None  # type: ignore
    Trainer = None  # type: ignore
    LightningStore = object  # type: ignore
    Tracer = object  # type: ignore

from newAgent.src.integration.agentlightning_agent import NewAgentLitAgent
from newAgent.src.integration.agentlightning_adapter import NewAgentDatasetAdapter
from newAgent.src.rl.schema import TaskSpec
from newAgent.src.tasks import classify_task_spec


class NewAgentLightningRunner:
    """Wire the newAgent runtime into Agent Lightning components."""

    def __init__(
        self,
        agent: NewAgentLitAgent,
        store: Optional[LightningStore] = None,
        tracer: Optional[Tracer] = None,
        adapter: Optional[NewAgentDatasetAdapter] = None,
    ):
        if InMemoryLightningStore is None or LitAgentRunner is None or OtelTracer is None or Trainer is None:
            raise RuntimeError("agentlightning is not installed")
        self.agent = agent
        self.store = store or InMemoryLightningStore()
        self.tracer = tracer or OtelTracer()
        self.adapter = adapter or NewAgentDatasetAdapter()
        self.runner = LitAgentRunner(self.tracer)
        self.trainer = Trainer(store=self.store, runner=self.runner, tracer=self.tracer, adapter=self.adapter)

    def _append_jsonl(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _export_dataset(self, rollout_id: str, records: list[dict]) -> Path:
        export_path = Path(__file__).resolve().parents[3] / "logs" / "agentlightning" / f"{rollout_id}.jsonl"
        for record in records:
            self._append_jsonl(export_path, record)
        return export_path

    async def run_once_async(self, task: TaskSpec, resources=None, mode: str = "train"):
        normalized_task = classify_task_spec(task)
        with self.runner.run_context(agent=self.agent, store=self.store):
            rollout = await self.runner.step(normalized_task, resources=resources, mode=mode)
            spans = await self.store.query_spans(rollout_id=rollout.rollout_id)
            dataset_records = self.adapter.adapt(spans)
            transitions = self.adapter.extract_transitions(spans)
            episodes = self.adapter.extract_episodes(spans)
            policy_triplets = self.adapter.extract_policy_triplets(spans)
            export_path = self._export_dataset(rollout.rollout_id, dataset_records + policy_triplets)
            return {
                "rollout": rollout,
                "spans": spans,
                "dataset_records": dataset_records,
                "transitions": transitions,
                "episodes": episodes,
                "policy_triplets": policy_triplets,
                "export_path": str(export_path),
            }

    def run_once(self, task: TaskSpec, resources=None, mode: str = "train"):
        return asyncio.run(self.run_once_async(task, resources=resources, mode=mode))


__all__ = ["NewAgentLightningRunner"]
