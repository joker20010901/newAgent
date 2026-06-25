"""Replay inspection utilities for open chart-agent traces."""

from __future__ import annotations

import json
from html import escape
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence


@dataclass
class ReplayStepSummary:
    """Compact replay summary for one open trace step."""

    step_index: int
    task_id: str
    action_skill: str
    verification_status: str
    reward: float
    screenshot_path: str = ""
    failure_type: str = ""
    bbox: Optional[List[float]] = None
    recovery_strategy: str = ""
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_index": self.step_index,
            "task_id": self.task_id,
            "action_skill": self.action_skill,
            "verification_status": self.verification_status,
            "reward": self.reward,
            "screenshot_path": self.screenshot_path,
            "failure_type": self.failure_type,
            "bbox": self.bbox,
            "recovery_strategy": self.recovery_strategy,
            "notes": list(self.notes),
        }


class ReplayInspector:
    """Summarize and render open traces for debugging and failure analysis."""

    def summarize(self, records: Sequence[Dict[str, Any]]) -> List[ReplayStepSummary]:
        summaries: list[ReplayStepSummary] = []
        for record in records:
            payload = self._trace_payload(record)
            if not payload:
                continue
            observation = dict(payload.get("observation") or {})
            action = dict(payload.get("action") or {})
            verification = dict(payload.get("verification") or {})
            details = dict(verification.get("details") or {})
            recovery = dict(payload.get("recovery") or {})
            summaries.append(
                ReplayStepSummary(
                    step_index=int(payload.get("step_index") or 0),
                    task_id=str(payload.get("task_id") or ""),
                    action_skill=str(action.get("skill") or ""),
                    verification_status=str(verification.get("status") or "unknown"),
                    reward=float(payload.get("reward") or 0.0),
                    screenshot_path=str(observation.get("screenshot_path") or ""),
                    failure_type=str(
                        details.get("failure_type")
                        or details.get("result_error")
                        or payload.get("failure_type")
                        or ""
                    ),
                    bbox=self._action_bbox(action),
                    recovery_strategy=str(recovery.get("strategy") or ""),
                    notes=self._notes(payload),
                )
            )
        return summaries

    def render_markdown(self, records: Sequence[Dict[str, Any]]) -> str:
        summaries = self.summarize(records)
        lines = ["# Interactive Chart Agent Replay", ""]
        if not summaries:
            lines.append("No replayable open trace steps found.")
            return "\n".join(lines)
        for item in summaries:
            lines.extend(
                [
                    f"## Step {item.step_index} | {item.action_skill}",
                    "",
                    f"- task_id: `{item.task_id}`",
                    f"- status: `{item.verification_status}`",
                    f"- reward: `{item.reward:.4f}`",
                    f"- bbox: `{item.bbox}`",
                    f"- failure_type: `{item.failure_type}`",
                    f"- recovery: `{item.recovery_strategy}`",
                ]
            )
            if item.screenshot_path:
                lines.append(f"- screenshot: `{item.screenshot_path}`")
            for note in item.notes:
                lines.append(f"- note: {note}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def write_markdown(self, records: Sequence[Dict[str, Any]], path: str | Path) -> Path:
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self.render_markdown(records), encoding="utf-8")
        return output_path

    def render_html(self, records: Sequence[Dict[str, Any]], path: str | Path) -> Path:
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        for record in records:
            payload = self._trace_payload(record)
            if not payload:
                continue
            observation = dict(payload.get("observation") or {})
            action = dict(payload.get("action") or {})
            verification = dict(payload.get("verification") or {})
            recovery = dict(payload.get("recovery") or {})
            bbox = self._action_bbox(action)
            screenshot = str(observation.get("screenshot_path") or "")
            overlay = ""
            if bbox:
                left, top, right, bottom = bbox
                overlay = (
                    f'<div class="bbox" style="left:{left}px;top:{top}px;'
                    f'width:{max(0.0, right - left)}px;height:{max(0.0, bottom - top)}px"></div>'
                )
            image = (
                f'<div class="shot"><img src="{escape(screenshot)}" alt="step screenshot">{overlay}</div>'
                if screenshot
                else '<div class="shot empty">No screenshot</div>'
            )
            notes = "".join(f"<li>{escape(note)}</li>" for note in self._notes(payload))
            rows.append(
                "\n".join(
                    [
                        '<section class="step">',
                        f'<h2>Step {int(payload.get("step_index") or 0)} | {escape(str(action.get("skill") or ""))}</h2>',
                        image,
                        '<dl>',
                        f'<dt>Status</dt><dd>{escape(str(verification.get("status") or "unknown"))}</dd>',
                        f'<dt>Reward</dt><dd>{float(payload.get("reward") or 0.0):.4f}</dd>',
                        f'<dt>Failure</dt><dd>{escape(str(payload.get("failure_type") or ""))}</dd>',
                        f'<dt>Recovery</dt><dd>{escape(str(recovery.get("strategy") or ""))}</dd>',
                        '</dl>',
                        f'<ul>{notes}</ul>' if notes else "",
                        '</section>',
                    ]
                )
            )
        html = "\n".join(
            [
                "<!doctype html>",
                '<html lang="en">',
                "<head>",
                '<meta charset="utf-8">',
                "<title>Interactive Chart Agent Replay</title>",
                "<style>",
                "body{font-family:Arial,sans-serif;margin:24px;background:#f7f7f5;color:#1f2933}",
                ".step{margin:0 0 24px;padding:16px;border:1px solid #d8d8d3;background:#fff;border-radius:6px}",
                ".shot{position:relative;display:inline-block;min-width:320px;min-height:120px;background:#eee;overflow:auto}",
                ".shot img{display:block;max-width:none}",
                ".shot.empty{display:flex;align-items:center;justify-content:center;color:#667085}",
                ".bbox{position:absolute;border:2px solid #e11d48;background:rgba(225,29,72,.12);pointer-events:none}",
                "dl{display:grid;grid-template-columns:90px minmax(0,1fr);gap:6px 12px}",
                "dt{font-weight:700}",
                "</style>",
                "</head>",
                "<body>",
                "<h1>Interactive Chart Agent Replay</h1>",
                "\n".join(rows) if rows else "<p>No replayable open trace steps found.</p>",
                "</body>",
                "</html>",
            ]
        )
        output_path.write_text(html, encoding="utf-8")
        return output_path

    def load_jsonl(self, path: str | Path) -> List[Dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        with Path(path).open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    rows.append(json.loads(line))
        return rows

    def _trace_payload(self, record: Dict[str, Any]) -> Dict[str, Any]:
        if "trace_step" in record and isinstance(record["trace_step"], dict):
            return dict(record["trace_step"])
        if {"observation", "chart_state", "action", "verification"}.issubset(record):
            return dict(record)
        if record.get("record_type") in {"transition", "terminal_transition"}:
            metadata = dict(record.get("metadata") or {})
            return {
                "episode_id": record.get("episode_id"),
                "task_id": record.get("task_id"),
                "step_index": record.get("step_index"),
                "observation": record.get("observation"),
                "chart_state": metadata.get("chart_state"),
                "grounding_candidates": metadata.get("grounding_candidates") or [],
                "action": record.get("action"),
                "execution_result": record.get("result"),
                "verification": record.get("verification"),
                "reward": record.get("reward", 0.0),
                "recovery": metadata.get("recovery") or {},
            }
        return {}

    def _action_bbox(self, action: Dict[str, Any]) -> Optional[List[float]]:
        params = dict(action.get("params") or {})
        target_region = params.get("target_region")
        bbox = params.get("bbox") or params.get("target_bbox")
        if isinstance(target_region, dict):
            bbox = bbox or target_region.get("bbox")
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            try:
                return [float(value) for value in bbox]
            except (TypeError, ValueError):
                return None
        return None

    def _notes(self, payload: Dict[str, Any]) -> List[str]:
        notes: list[str] = []
        metadata = dict(payload.get("metadata") or {})
        plan = dict(metadata.get("interaction_plan") or {})
        if plan.get("primary_skill"):
            notes.append(f"plan_primary_skill={plan.get('primary_skill')}")
        candidates = list(payload.get("grounding_candidates") or [])
        if candidates:
            notes.append(f"top_grounding={candidates[0].get('candidate_id', 'unknown')}")
        refinement = dict(metadata.get("grounded_action_refinement") or {})
        if refinement.get("notes"):
            notes.append(f"refinement_notes={','.join(str(item) for item in refinement.get('notes') or [])}")
        execution = dict(payload.get("execution_result") or {})
        if execution.get("error"):
            notes.append(f"execution_error={execution['error']}")
        return notes


__all__ = ["ReplayInspector", "ReplayStepSummary"]
