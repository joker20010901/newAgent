"""Backend-neutral runtime interfaces.

The policy/reward/triplet layer should not care whether the surface is a web
page, a static image, a PDF page, or a desktop window. Concrete backends provide
observation, execution, and state signals while the environment keeps the
training protocol stable.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List, Optional, Protocol, runtime_checkable

from newAgent.src.rl.schema import EXECUTABLE_SKILL_ACTIONS, TaskSpec


@dataclass
class BackendCapabilities:
    """Executable skill capabilities for one runtime backend."""

    backend_type: str
    surface_type: str
    executable_skills: List[str] = field(default_factory=list)
    observation_sources: List[str] = field(default_factory=list)
    state_signals: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.executable_skills:
            self.executable_skills = sorted(EXECUTABLE_SKILL_ACTIONS)
        self.executable_skills = [
            skill for skill in _ordered_unique(self.executable_skills)
            if skill in EXECUTABLE_SKILL_ACTIONS
        ]

    def filter_skills(self, skills: Iterable[str]) -> List[str]:
        executable = set(self.executable_skills)
        return [skill for skill in _ordered_unique(skills) if skill in executable]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "backend_type": self.backend_type,
            "surface_type": self.surface_type,
            "executable_skills": list(self.executable_skills),
            "observation_sources": list(self.observation_sources),
            "state_signals": list(self.state_signals),
        }


@runtime_checkable
class RuntimeBackend(Protocol):
    """Protocol implemented by web, image, PDF, desktop, or notebook backends."""

    capabilities: BackendCapabilities

    @property
    def browser(self) -> Any:
        """Compatibility handle for legacy browser-based skills."""
        ...

    def build_state(self, planner: Any, task: str, history: Optional[List[Dict[str, Any]]] = None) -> Any:
        ...

    def analyze_state(self, planner: Any, task: str, state: Any) -> Dict[str, Any]:
        ...

    def decide_next_action(self, planner: Any, task: str, state: Any, analysis: Dict[str, Any]) -> Dict[str, Any]:
        ...

    def execute_policy_action(self, planner: Any, action: Any, *, task_id: Optional[str] = None) -> Dict[str, Any]:
        ...

    def execute_step(self, planner: Any, step: Dict[str, Any], *, task_id: Optional[str] = None) -> Dict[str, Any]:
        ...

    def run_layered_task(
        self,
        planner: Any,
        task: str,
        *,
        task_id: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        ...


class BrowserRuntimeBackend:
    """Runtime backend adapter for the existing BrowserManager path."""

    def __init__(self, browser: Any, capabilities: Optional[BackendCapabilities] = None):
        self._browser = browser
        self.capabilities = capabilities or BackendCapabilities(
            backend_type="browser",
            surface_type="web",
            executable_skills=sorted(EXECUTABLE_SKILL_ACTIONS),
            observation_sources=["screenshot", "dom_probe", "accessibility", "svg"],
            state_signals=[
                "execution_success",
                "tooltip_visible",
                "ui_state_changed",
                "target_visible",
                "view_changed",
                "brush_extent",
            ],
        )

    @property
    def browser(self) -> Any:
        return self._browser

    def build_state(self, planner: Any, task: str, history: Optional[List[Dict[str, Any]]] = None) -> Any:
        return planner.build_state(self.browser, task, history=history)

    def analyze_state(self, planner: Any, task: str, state: Any) -> Dict[str, Any]:
        return planner.analyze_state(self.browser, task, state)

    def decide_next_action(self, planner: Any, task: str, state: Any, analysis: Dict[str, Any]) -> Dict[str, Any]:
        return planner.decide_next_action(task, state, analysis)

    def execute_policy_action(self, planner: Any, action: Any, *, task_id: Optional[str] = None) -> Dict[str, Any]:
        return planner.execute_policy_action(self.browser, action, task_id=task_id)

    def execute_step(self, planner: Any, step: Dict[str, Any], *, task_id: Optional[str] = None) -> Dict[str, Any]:
        return planner.execute_step(self.browser, step, task_id=task_id)

    def run_layered_task(
        self,
        planner: Any,
        task: str,
        *,
        task_id: Optional[str] = None,
        history: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        return planner.run_layered_task(self.browser, task, task_id=task_id, history=history)


def backend_from_browser(browser: Any | None) -> Optional[RuntimeBackend]:
    if browser is None:
        return None
    if isinstance(browser, RuntimeBackend):
        return browser
    return BrowserRuntimeBackend(browser)


def apply_backend_capabilities(task_spec: TaskSpec, backend: RuntimeBackend | None) -> TaskSpec:
    """Constrain executable task skills to what the current backend can run."""
    if backend is None:
        return task_spec
    allowed_skills = backend.capabilities.filter_skills(task_spec.allowed_skills)
    if not allowed_skills:
        allowed_skills = ["vision_analyze", "stop"]
    metadata = dict(task_spec.metadata)
    metadata["runtime_backend"] = backend.capabilities.to_dict()
    return replace(task_spec, allowed_skills=allowed_skills, metadata=metadata)


def _ordered_unique(values: Iterable[str]) -> List[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        if value not in seen:
            output.append(value)
            seen.add(value)
    return output


__all__ = [
    "BackendCapabilities",
    "BrowserRuntimeBackend",
    "RuntimeBackend",
    "apply_backend_capabilities",
    "backend_from_browser",
]
