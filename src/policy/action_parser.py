"""Parse and validate policy model actions."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, Optional

from newAgent.src.rl.schema import EXECUTABLE_SKILL_ACTIONS, META_SKILL_ACTIONS, SkillAction


class PolicyActionParser:
    """Convert raw model output into a safe SkillAction."""

    def parse(self, raw_output: Any, *, allowed_skills: Optional[Iterable[str]] = None) -> SkillAction:
        allowed = list(allowed_skills or [])
        payload = self._coerce_payload(raw_output)
        if payload is None:
            return self._invalid_action(raw_output, "Model output is not valid JSON object.")

        skill = str(payload.get("skill", "") or "").strip()
        if not skill and payload.get("tool"):
            payload["skill"] = payload.get("tool")
            skill = str(payload.get("skill", "") or "").strip()
        if not skill:
            return self._invalid_action(raw_output, "Missing skill field.")

        payload = dict(payload)
        if "params" not in payload and "args" in payload:
            payload["params"] = payload.get("args")
        if "reason" not in payload and "reasoning" in payload:
            payload["reason"] = payload.get("reasoning")
        if "reason" not in payload and "description" in payload:
            payload["reason"] = payload.get("description")

        if skill in META_SKILL_ACTIONS:
            return SkillAction.from_dict(payload)

        if skill not in EXECUTABLE_SKILL_ACTIONS:
            return SkillAction(
                skill="unsupported",
                params={
                    "requested_skill": skill,
                    "reason": "Policy requested an unknown skill.",
                    "raw_output": self._raw_text(raw_output),
                },
                reason=f"Unknown skill requested: {skill}",
                confidence=0.0,
            )

        if allowed and skill not in allowed:
            return SkillAction(
                skill="request_capability",
                params={
                    "missing_capability": skill,
                    "reason": "Policy requested an executable skill that is not allowed for this task.",
                    "allowed_skills": allowed,
                    "raw_output": payload,
                },
                reason=f"Skill is not allowed for this task: {skill}",
                confidence=float(payload.get("confidence", 0.0) or 0.0),
            )

        try:
            return SkillAction.from_dict(payload, allowed_skills=allowed)
        except (TypeError, ValueError) as exc:
            return self._invalid_action(raw_output, str(exc))

    def _coerce_payload(self, raw_output: Any) -> Optional[Dict[str, Any]]:
        if isinstance(raw_output, SkillAction):
            return raw_output.to_dict()
        if isinstance(raw_output, dict):
            return raw_output
        if not isinstance(raw_output, str):
            return None

        text = self._strip_code_fence(raw_output.strip())
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, flags=re.DOTALL)
            if not match:
                return None
            try:
                payload = json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
        return payload if isinstance(payload, dict) else None

    def _strip_code_fence(self, text: str) -> str:
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\s*```$", "", text)
        return text.strip()

    def _invalid_action(self, raw_output: Any, error: str) -> SkillAction:
        return SkillAction(
            skill="invalid_action",
            params={"error": error, "raw_output": self._raw_text(raw_output)},
            reason=error,
            confidence=0.0,
        )

    def _raw_text(self, raw_output: Any) -> str:
        if isinstance(raw_output, str):
            return raw_output
        try:
            return json.dumps(raw_output, ensure_ascii=False)
        except TypeError:
            return str(raw_output)


def parse_policy_action(raw_output: Any, *, allowed_skills: Optional[Iterable[str]] = None) -> SkillAction:
    return PolicyActionParser().parse(raw_output, allowed_skills=allowed_skills)


__all__ = ["PolicyActionParser", "parse_policy_action"]
