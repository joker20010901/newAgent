from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Sequence, Tuple

if TYPE_CHECKING:
    from datasets import Dataset

from .format import summarize_step_for_history, transition_to_sft_record


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def load_transition_records(paths: Sequence[Path]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for p in paths:
        rows = _read_jsonl(p)
        for row in rows:
            if row.get("record_type") == "transition" or ("action" in row and ("state" in row or "observation" in row)):
                records.append(row)
    return records


def build_sft_records(
    records: Sequence[Dict[str, Any]],
    *,
    base_dir: Path | None,
    include_failed: bool,
    require_image: bool,
) -> List[Dict[str, Any]]:
    history_by_episode: dict[str, list[dict[str, Any]]] = defaultdict(list)
    output: List[Dict[str, Any]] = []

    for record in records:
        ep = str(record.get("episode_id") or "unknown")
        hist = history_by_episode[ep]

        sft = transition_to_sft_record(
            record,
            history=hist,
            base_dir=base_dir,
            require_image=require_image,
        )
        if sft is not None:
            if include_failed or sft.get("success", False):
                output.append(sft)

        hist.append(summarize_step_for_history(record))

    return output


def split_train_val(records: List[Dict[str, Any]], val_ratio: float, seed: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if not records:
        return [], []
    if val_ratio <= 0:
        return records, []
    shuffled = records[:]
    random.Random(seed).shuffle(shuffled)
    val_n = max(1, int(len(shuffled) * val_ratio))
    val = shuffled[:val_n]
    train = shuffled[val_n:]
    return train, val


def to_hf_dataset(records: Iterable[Dict[str, Any]]):
    from datasets import Dataset

    return Dataset.from_list(list(records))


def save_jsonl(records: Sequence[Dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for row in records:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
