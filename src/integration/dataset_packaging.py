"""Package triplet records and visual assets for training consumption."""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence


def package_triplet_dataset(
    policy_triplets: Sequence[Dict[str, Any]],
    output_dir: Path | str,
    *,
    asset_root: Path | str | None = None,
    copy_assets: bool = True,
) -> Dict[str, Any]:
    """Write triplets plus referenced image assets into a dataset folder."""
    output_root = Path(output_dir)
    assets_dir = output_root / "assets"
    records: List[Dict[str, Any]] = []
    asset_manifest: List[Dict[str, Any]] = []
    asset_root_path = Path(asset_root) if asset_root else None

    for index, triplet in enumerate(policy_triplets):
        record = deepcopy(triplet)
        for field_path in _image_field_paths(record):
            original = _get_nested(record, field_path)
            if not original:
                continue
            source_path = _resolve_asset_path(str(original), asset_root_path)
            if not source_path.exists():
                asset_manifest.append(
                    {
                        "record_index": index,
                        "field": ".".join(field_path),
                        "original": str(original),
                        "missing": True,
                    }
                )
                continue
            relative_asset = Path("assets") / f"{index:06d}_{source_path.name}"
            target_path = output_root / relative_asset
            if copy_assets:
                target_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_path, target_path)
            _set_nested(record, field_path, str(relative_asset).replace("\\", "/"))
            asset_manifest.append(
                {
                    "record_index": index,
                    "field": ".".join(field_path),
                    "original": str(source_path),
                    "packaged": str(relative_asset).replace("\\", "/"),
                    "missing": False,
                }
            )
        records.append(record)

    output_root.mkdir(parents=True, exist_ok=True)
    records_path = output_root / "policy_triplets.jsonl"
    manifest_path = output_root / "asset_manifest.json"
    with open(records_path, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    manifest = {
        "record_count": len(records),
        "asset_count": sum(1 for item in asset_manifest if not item.get("missing")),
        "missing_asset_count": sum(1 for item in asset_manifest if item.get("missing")),
        "assets": asset_manifest,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "records": records,
        "manifest": manifest,
        "records_path": str(records_path),
        "manifest_path": str(manifest_path),
        "assets_dir": str(assets_dir),
    }


def _image_field_paths(record: Dict[str, Any]) -> Iterable[List[str]]:
    candidate_paths = [
        ["prompt", "observation", "screenshot_path"],
        ["prompt", "observation", "surface_memory", "screenshot_path"],
        ["prompt", "observation", "page_memory", "screenshot_path"],
    ]
    seen: set[str] = set()
    for path in candidate_paths:
        value = _get_nested(record, path)
        if value and str(value) not in seen:
            seen.add(str(value))
            yield path


def _resolve_asset_path(value: str, asset_root: Path | None) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    if asset_root:
        return asset_root / path
    return path


def _get_nested(payload: Dict[str, Any], path: Sequence[str]) -> Any:
    current: Any = payload
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _set_nested(payload: Dict[str, Any], path: Sequence[str], value: Any) -> None:
    current: Any = payload
    for key in path[:-1]:
        current = current[key]
    current[path[-1]] = value


__all__ = ["package_triplet_dataset"]
