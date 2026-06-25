"""
Phase 1 layered path 的最小状态载体。
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FlowState:
    task: str
    screenshot_path: str
    probe_data: Dict[str, Any] = field(default_factory=dict)
    dom_hint: str = ""
    viewport: Dict[str, Any] = field(default_factory=dict)
    history: List[Dict[str, Any]] = field(default_factory=list)
    browser: Optional[Any] = None
    page_memory: Optional[Dict[str, Any]] = None
