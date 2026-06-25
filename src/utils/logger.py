"""
日志模块
提供统一的日志记录功能
"""
import json
import logging
import sys
from pathlib import Path
from typing import Any, Optional
from datetime import datetime
import yaml

try:
    from agentlightning.emitter import emit_object as agl_emit_object
    from agentlightning.emitter import emit_reward as agl_emit_reward
    from agentlightning.tracer.base import get_active_tracer as agl_get_active_tracer
except ImportError:  # pragma: no cover - optional dependency
    agl_emit_object = None
    agl_emit_reward = None
    agl_get_active_tracer = None


class Logger:
    """日志管理器（单例）"""

    _instance = None
    _logger = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance

    def _initialize(self):
        """初始化日志系统"""
        newagent_dir = Path(__file__).parent.parent.parent
        self._newagent_dir = newagent_dir
        config_path = newagent_dir / "config" / "settings.yaml"
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
                log_config = config.get("logging", {})
        else:
            log_config = {}

        level = log_config.get("level", "INFO")
        log_file = log_config.get("file", "logs/app.log")
        max_size = log_config.get("max_size", 10485760)
        backup_count = log_config.get("backup_count", 5)
        log_format = log_config.get(
            "format", "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )

        if not Path(log_file).is_absolute():
            log_file = str(newagent_dir / log_file)
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        self._rl_trajectory_path = newagent_dir / "logs" / "rl_trajectories.jsonl"
        self._rl_trajectory_path.parent.mkdir(parents=True, exist_ok=True)

        self._logger = logging.getLogger("visual_agent")
        self._logger.setLevel(getattr(logging, level))

        if not self._logger.handlers:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(getattr(logging, level))
            console_formatter = logging.Formatter(log_format)
            console_handler.setFormatter(console_formatter)
            self._logger.addHandler(console_handler)

            from logging.handlers import RotatingFileHandler

            file_handler = RotatingFileHandler(
                log_file, maxBytes=max_size, backupCount=backup_count, encoding="utf-8"
            )
            file_handler.setLevel(getattr(logging, level))
            file_formatter = logging.Formatter(log_format)
            file_handler.setFormatter(file_formatter)
            self._logger.addHandler(file_handler)

    def _append_jsonl(self, path: Path, payload: dict) -> None:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def has_active_training_tracer(self) -> bool:
        return bool(agl_get_active_tracer and agl_get_active_tracer() is not None)

    def emit_training_object(self, event_name: str, payload: Any, attributes: Optional[dict] = None) -> Any:
        if not (agl_emit_object and self.has_active_training_tracer()):
            return None
        attrs = {"newagent.event": event_name, **(attributes or {})}
        try:
            return agl_emit_object(payload, attributes=attrs, propagate=True)
        except Exception as e:
            self.warning(f"Failed to emit training object {event_name}: {e}")
            return None

    def emit_training_reward(self, reward: float, attributes: Optional[dict] = None) -> Any:
        if not (agl_emit_reward and self.has_active_training_tracer()):
            return None
        try:
            return agl_emit_reward(float(reward), attributes=attributes or {}, propagate=True)
        except Exception as e:
            self.warning(f"Failed to emit training reward: {e}")
            return None

    def debug(self, message: str, **kwargs):
        self._logger.debug(message, extra=kwargs)

    def info(self, message: str, **kwargs):
        self._logger.info(message, extra=kwargs)

    def warning(self, message: str, **kwargs):
        self._logger.warning(message, extra=kwargs)

    def error(self, message: str, exc_info: bool = False, **kwargs):
        self._logger.error(message, exc_info=exc_info, extra=kwargs)

    def critical(self, message: str, exc_info: bool = False, **kwargs):
        self._logger.critical(message, exc_info=exc_info, extra=kwargs)

    def log_step(self, step: int, action: str, status: str = "START"):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.info(f"[STEP {step}] [{status}] {action} @ {timestamp}")

    def log_skill_execution(
        self, skill_name: str, params: dict, result: dict, duration: float
    ):
        success = result.get("success", False)
        status = "SUCCESS" if success else "FAILED"
        self.info(
            f"[SKILL] {skill_name} - {status} - {duration:.2f}s",
            params=params,
            result=result,
        )

    def log_rl_transition(self, transition: Any) -> None:
        transition_payload = transition.to_dict() if hasattr(transition, "to_dict") else transition
        payload = {
            "record_type": "transition",
            "logged_at": datetime.now().isoformat(),
            **transition_payload,
        }
        self._append_jsonl(self._rl_trajectory_path, payload)
        self.info(
            f"[RL] transition episode={transition_payload.get('episode_id')} step={transition_payload.get('step_index')} done={transition_payload.get('done')}"
        )

    def log_rl_episode(self, summary: Any) -> None:
        summary_payload = summary.to_dict() if hasattr(summary, "to_dict") else summary
        payload = {
            "record_type": "episode",
            "logged_at": datetime.now().isoformat(),
            **summary_payload,
        }
        self._append_jsonl(self._rl_trajectory_path, payload)
        self.info(
            f"[RL] episode episode={summary_payload.get('episode_id')} total_reward={summary_payload.get('total_reward')} steps={summary_payload.get('steps', len(summary_payload.get('transitions', [])))}"
        )

    def log_error_with_screenshot(
        self, error: str, screenshot_path: Optional[str] = None
    ):
        self.error(f"Error occurred: {error}", exc_info=True)
        if screenshot_path:
            self.info(f"Screenshot saved: {screenshot_path}")


logger = Logger()


def debug(message: str, **kwargs):
    logger.debug(message, **kwargs)


def info(message: str, **kwargs):
    logger.info(message, **kwargs)


def warning(message: str, **kwargs):
    logger.warning(message, **kwargs)


def error(message: str, exc_info: bool = False, **kwargs):
    logger.error(message, exc_info=exc_info, **kwargs)


def critical(message: str, exc_info: bool = False, **kwargs):
    logger.critical(message, exc_info=exc_info, **kwargs)
