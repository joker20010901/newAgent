"""Benchmark reporting utilities for interaction traces."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Sequence


STATE_DIFF_SIGNAL_KEYS = [
    "tooltip_changed",
    "control_state_changed",
    "mark_state_changed",
    "selected_count_changed",
    "brush_extent_changed",
    "axis_domain_changed",
    "viewport_changed",
    "target_visible_changed",
]

REAL_BACKEND_HINTS = ("playwright_mouse", "browser_mouse")


def load_open_trace_steps(paths: str | Path | Iterable[str | Path]) -> List[Dict[str, Any]]:
    """Load one or more OpenTrace JSONL files."""
    path_values = [paths] if isinstance(paths, (str, Path)) else list(paths)
    rows: list[dict[str, Any]] = []
    for path_value in path_values:
        path = Path(path_value)
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    rows.append(json.loads(line))
    return rows


def write_benchmark_report(path: str | Path, report: Dict[str, Any]) -> Path:
    """Write a benchmark report as JSON."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def summarize_interaction_benchmark(steps: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize OpenTrace steps into adapter/library/skill coverage metrics."""
    rows = [dict(step or {}) for step in steps]
    by_adapter: dict[str, dict[str, Any]] = {}
    by_library: dict[str, dict[str, Any]] = {}
    by_skill: dict[str, dict[str, Any]] = {}
    episodes: dict[str, dict[str, Any]] = {}
    rewards: list[float] = []
    real_backend_count = 0
    state_diff_verified_success_count = 0
    state_diff_signal_counts = {key: 0 for key in STATE_DIFF_SIGNAL_KEYS}

    for row in rows:
        chart_state = _chart_state(row)
        metadata = dict(chart_state.get("metadata") or {})
        adapter = _clean(metadata.get("adapter")) or _clean(metadata.get("chart_library")) or "unknown"
        library = _clean(metadata.get("chart_library")) or adapter
        render_type = _clean(chart_state.get("render_type")) or "unknown"
        action = dict(row.get("action") or {})
        skill = _clean(action.get("skill")) or "unknown"
        verification = dict(row.get("verification") or {})
        status = _clean(verification.get("status")) or "unknown"
        reward = _float(row.get("reward"))
        rewards.append(reward)
        execution = dict(row.get("execution_result") or {})
        backend = _clean(execution.get("backend")) or "unknown"
        if _is_real_backend(backend):
            real_backend_count += 1
        state_diff = _state_diff(row)
        signals = _active_state_diff_signals(state_diff)
        for signal in signals:
            state_diff_signal_counts[signal] += 1
        success = status == "success"
        if success and _has_state_diff_evidence(state_diff):
            state_diff_verified_success_count += 1

        _update_bucket(
            by_adapter.setdefault(adapter, _new_bucket(adapter)),
            row=row,
            status=status,
            reward=reward,
            skill=skill,
            backend=backend,
            render_type=render_type,
            signals=signals,
        )
        _update_bucket(
            by_library.setdefault(library, _new_bucket(library)),
            row=row,
            status=status,
            reward=reward,
            skill=skill,
            backend=backend,
            render_type=render_type,
            signals=signals,
        )
        _update_bucket(
            by_skill.setdefault(skill, _new_bucket(skill)),
            row=row,
            status=status,
            reward=reward,
            skill=skill,
            backend=backend,
            render_type=render_type,
            signals=signals,
        )
        episode_id = _clean(row.get("episode_id")) or f"episode_{len(episodes)}"
        _update_episode(
            episodes.setdefault(episode_id, _new_episode(episode_id)),
            row=row,
            adapter=adapter,
            library=library,
            skill=skill,
            status=status,
            reward=reward,
            signals=signals,
            backend=backend,
        )

    finalized_episodes = [_finalize_episode(value) for value in episodes.values()]
    multi_step_episodes = [episode for episode in finalized_episodes if episode["step_count"] > 1]
    successful_episodes = [episode for episode in finalized_episodes if episode["final_status"] == "success"]
    success_steps = sum(1 for row in rows if (row.get("verification") or {}).get("status") == "success")
    status_counts = _status_counts(rows)
    report = {
        "totals": {
            "step_count": len(rows),
            "episode_count": len(finalized_episodes),
            "success_step_count": success_steps,
            "success_step_rate": _rate(success_steps, len(rows)),
            "successful_episode_count": len(successful_episodes),
            "successful_episode_rate": _rate(len(successful_episodes), len(finalized_episodes)),
            "multi_step_episode_count": len(multi_step_episodes),
            "state_diff_verified_success_count": state_diff_verified_success_count,
            "real_backend_step_count": real_backend_count,
            "avg_reward": mean(rewards) if rewards else 0.0,
            "min_reward": min(rewards) if rewards else 0.0,
            "max_reward": max(rewards) if rewards else 0.0,
            "verification_statuses": status_counts,
        },
        "coverage": {
            "adapters": sorted(by_adapter),
            "libraries": sorted(by_library),
            "skills": sorted(by_skill),
            "state_diff_signals": sorted([key for key, value in state_diff_signal_counts.items() if value > 0]),
            "real_backends": sorted(
                {
                    _clean((row.get("execution_result") or {}).get("backend")) or "unknown"
                    for row in rows
                    if _is_real_backend(_clean((row.get("execution_result") or {}).get("backend")) or "")
                }
            ),
        },
        "state_diff_signal_counts": {key: value for key, value in state_diff_signal_counts.items() if value > 0},
        "by_adapter": {key: _finalize_bucket(value) for key, value in sorted(by_adapter.items())},
        "by_library": {key: _finalize_bucket(value) for key, value in sorted(by_library.items())},
        "by_skill": {key: _finalize_bucket(value) for key, value in sorted(by_skill.items())},
        "episodes": sorted(finalized_episodes, key=lambda item: item["episode_id"]),
    }
    return report


def evaluate_benchmark_gates(
    report: Dict[str, Any],
    *,
    required_adapters: Iterable[str] = (),
    required_state_diff_signals: Iterable[str] = (),
    min_successful_episode_rate: float | None = None,
    min_multi_step_episodes: int = 0,
    require_real_backend: bool = False,
) -> Dict[str, Any]:
    """Evaluate high-level benchmark readiness gates for a report."""
    coverage = dict(report.get("coverage") or {})
    totals = dict(report.get("totals") or {})
    adapters = set(coverage.get("adapters") or [])
    signals = set(coverage.get("state_diff_signals") or [])
    required_adapter_set = {str(item) for item in required_adapters}
    required_signal_set = {str(item) for item in required_state_diff_signals}
    checks = {
        "required_adapters": {
            "passed": required_adapter_set.issubset(adapters),
            "missing": sorted(required_adapter_set - adapters),
            "actual": sorted(adapters),
        },
        "required_state_diff_signals": {
            "passed": required_signal_set.issubset(signals),
            "missing": sorted(required_signal_set - signals),
            "actual": sorted(signals),
        },
        "successful_episode_rate": {
            "passed": True,
            "minimum": min_successful_episode_rate,
            "actual": float(totals.get("successful_episode_rate") or 0.0),
        },
        "multi_step_episodes": {
            "passed": int(totals.get("multi_step_episode_count") or 0) >= int(min_multi_step_episodes),
            "minimum": int(min_multi_step_episodes),
            "actual": int(totals.get("multi_step_episode_count") or 0),
        },
        "real_backend": {
            "passed": (not require_real_backend) or bool(totals.get("real_backend_step_count")),
            "required": bool(require_real_backend),
            "actual_count": int(totals.get("real_backend_step_count") or 0),
        },
    }
    if min_successful_episode_rate is not None:
        checks["successful_episode_rate"]["passed"] = (
            float(totals.get("successful_episode_rate") or 0.0) >= float(min_successful_episode_rate)
        )
    passed = all(bool(check.get("passed")) for check in checks.values())
    return {"passed": passed, "checks": checks}


def _chart_state(row: Dict[str, Any]) -> Dict[str, Any]:
    chart_state = row.get("chart_state")
    if isinstance(chart_state, dict):
        return chart_state
    observation = dict(row.get("observation") or {})
    chart_state = observation.get("chart_state")
    return dict(chart_state or {})


def _state_diff(row: Dict[str, Any]) -> Dict[str, Any]:
    state_diff = row.get("state_diff")
    if isinstance(state_diff, dict):
        return state_diff
    verification = dict(row.get("verification") or {})
    details = dict(verification.get("details") or {})
    return dict(details.get("state_diff") or {})


def _active_state_diff_signals(state_diff: Dict[str, Any]) -> List[str]:
    return [key for key in STATE_DIFF_SIGNAL_KEYS if bool(state_diff.get(key))]


def _has_state_diff_evidence(state_diff: Dict[str, Any]) -> bool:
    return bool(state_diff.get("changed")) or bool(_active_state_diff_signals(state_diff))


def _new_bucket(name: str) -> Dict[str, Any]:
    return {
        "name": name,
        "step_count": 0,
        "success_count": 0,
        "partial_count": 0,
        "fail_count": 0,
        "rewards": [],
        "episodes": set(),
        "tasks": set(),
        "skills": {},
        "backends": {},
        "render_types": {},
        "state_diff_signals": {},
    }


def _update_bucket(
    bucket: Dict[str, Any],
    *,
    row: Dict[str, Any],
    status: str,
    reward: float,
    skill: str,
    backend: str,
    render_type: str,
    signals: Sequence[str],
) -> None:
    bucket["step_count"] += 1
    bucket["success_count"] += 1 if status == "success" else 0
    bucket["partial_count"] += 1 if status == "partial" else 0
    bucket["fail_count"] += 1 if status == "fail" else 0
    bucket["rewards"].append(reward)
    bucket["episodes"].add(_clean(row.get("episode_id")) or "")
    bucket["tasks"].add(_clean(row.get("task_id")) or "")
    _increment(bucket["skills"], skill)
    _increment(bucket["backends"], backend)
    _increment(bucket["render_types"], render_type)
    for signal in signals:
        _increment(bucket["state_diff_signals"], signal)


def _finalize_bucket(bucket: Dict[str, Any]) -> Dict[str, Any]:
    rewards = list(bucket.get("rewards") or [])
    step_count = int(bucket.get("step_count") or 0)
    return {
        "step_count": step_count,
        "success_count": int(bucket.get("success_count") or 0),
        "partial_count": int(bucket.get("partial_count") or 0),
        "fail_count": int(bucket.get("fail_count") or 0),
        "success_rate": _rate(bucket.get("success_count") or 0, step_count),
        "avg_reward": mean(rewards) if rewards else 0.0,
        "episodes": sorted(item for item in bucket.get("episodes", set()) if item),
        "tasks": sorted(item for item in bucket.get("tasks", set()) if item),
        "skills": dict(sorted(bucket.get("skills", {}).items())),
        "backends": dict(sorted(bucket.get("backends", {}).items())),
        "render_types": dict(sorted(bucket.get("render_types", {}).items())),
        "state_diff_signals": dict(sorted(bucket.get("state_diff_signals", {}).items())),
    }


def _new_episode(episode_id: str) -> Dict[str, Any]:
    return {
        "episode_id": episode_id,
        "steps": [],
        "adapters": set(),
        "libraries": set(),
        "skills": [],
        "statuses": [],
        "signals": set(),
        "backends": set(),
        "reward": 0.0,
    }


def _update_episode(
    episode: Dict[str, Any],
    *,
    row: Dict[str, Any],
    adapter: str,
    library: str,
    skill: str,
    status: str,
    reward: float,
    signals: Sequence[str],
    backend: str,
) -> None:
    step_index = int(row.get("step_index") or len(episode["steps"]))
    episode["steps"].append({"step_index": step_index, "skill": skill, "status": status, "reward": reward})
    episode["adapters"].add(adapter)
    episode["libraries"].add(library)
    episode["skills"].append(skill)
    episode["statuses"].append(status)
    episode["signals"].update(signals)
    episode["backends"].add(backend)
    episode["reward"] += reward


def _finalize_episode(episode: Dict[str, Any]) -> Dict[str, Any]:
    steps = sorted(episode.get("steps") or [], key=lambda item: item["step_index"])
    final_status = steps[-1]["status"] if steps else "unknown"
    return {
        "episode_id": episode["episode_id"],
        "step_count": len(steps),
        "final_status": final_status,
        "success": final_status == "success",
        "total_reward": float(episode.get("reward") or 0.0),
        "adapters": sorted(episode.get("adapters") or []),
        "libraries": sorted(episode.get("libraries") or []),
        "skills": list(episode.get("skills") or []),
        "statuses": list(episode.get("statuses") or []),
        "state_diff_signals": sorted(episode.get("signals") or []),
        "backends": sorted(episode.get("backends") or []),
        "steps": steps,
    }


def _status_counts(rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        status = _clean((row.get("verification") or {}).get("status")) or "unknown"
        _increment(counts, status)
    return dict(sorted(counts.items()))


def _increment(counter: Dict[str, int], key: str) -> None:
    counter[key] = counter.get(key, 0) + 1


def _is_real_backend(backend: str) -> bool:
    normalized = str(backend or "").lower()
    return any(hint in normalized for hint in REAL_BACKEND_HINTS)


def _clean(value: Any) -> str:
    return str(value or "").strip().lower()


def _float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _rate(numerator: Any, denominator: Any) -> float:
    try:
        denom = float(denominator)
        if denom <= 0:
            return 0.0
        return float(numerator) / denom
    except (TypeError, ValueError):
        return 0.0


__all__ = [
    "STATE_DIFF_SIGNAL_KEYS",
    "evaluate_benchmark_gates",
    "load_open_trace_steps",
    "summarize_interaction_benchmark",
    "write_benchmark_report",
]
