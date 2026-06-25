"""
VLM客户端模块
封装与通义千问VLM的交互
"""
import base64
import json
import mimetypes
import os
import re
from typing import List, Dict, Optional, Any
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

from newAgent.src.utils.logger import logger

try:
    import dashscope
    from dashscope import MultiModalConversation
except ImportError:  # pragma: no cover - optional dependency
    dashscope = None
    MultiModalConversation = None


class VLMClient:
    """VLM客户端（支持qwen-vl-max）"""

    def __init__(self):
        """初始化VLM客户端"""
        self.newagent_dir = Path(__file__).parent.parent.parent
        load_dotenv(self.newagent_dir / ".env", override=False)
        config_path = self.newagent_dir / "config" / "settings.yaml"
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
            self.vlm_config = config.get("vlm", {})

        self.provider = self.vlm_config.get("provider", "qwen").lower()
        self.model = self.vlm_config.get("model", "qwen-vl-max")
        model_env = self.vlm_config.get("model_env")
        if model_env and os.getenv(model_env):
            self.model = os.getenv(model_env)
        self.max_tokens = self.vlm_config.get("max_tokens", 4096)
        self.temperature = self.vlm_config.get("temperature", 0.7)
        self.timeout = self.vlm_config.get("timeout", 60)
        self.base_url = self._resolve_base_url()

        self.available = True
        self.unavailable_reason = ""

        self.api_key_env = self.vlm_config.get("api_key_env", "DASHSCOPE_API_KEY")
        self.api_key = os.getenv(self.api_key_env)

        if self.provider in {"openai", "openai-compatible", "vllm"}:
            if not self.base_url:
                self.available = False
                self.unavailable_reason = "OpenAI-compatible base_url is not configured"
            elif not self.api_key:
                self.api_key = "dummy"
        elif dashscope is None or MultiModalConversation is None:
            self.available = False
            self.unavailable_reason = "dashscope is not installed"
        elif not self.api_key:
            self.available = False
            self.unavailable_reason = f"Environment variable {self.api_key_env} not set"
        else:
            dashscope.api_key = self.api_key

        if self.available:
            logger.info(f"VLMClient initialized with provider={self.provider}, model={self.model}")
        else:
            logger.warning(f"VLMClient unavailable: {self.unavailable_reason}")

    def _resolve_base_url(self) -> str:
        base_url_env = self.vlm_config.get("base_url_env", "OPENAI_BASE_URL")
        base_url = os.getenv(base_url_env) or self.vlm_config.get("base_url", "")
        return base_url.rstrip("/")

    def _image_to_data_url(self, image_path: str) -> Optional[str]:
        path = Path(image_path)
        if not path.exists():
            logger.warning(f"Image not found: {image_path}")
            return None

        mime_type, _ = mimetypes.guess_type(str(path))
        if not mime_type:
            mime_type = "image/png"
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime_type};base64,{encoded}"

    def _parse_response(self, result: str, response_format: str) -> Any:
        if response_format != "json":
            return result

        try:
            cleaned_result = result.strip()
            if cleaned_result.startswith("```"):
                cleaned_result = re.sub(r"^```(?:json)?\s*\n", "", cleaned_result)
                cleaned_result = re.sub(r"\n```\s*$", "", cleaned_result)
            return json.loads(cleaned_result)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON response: {result}")
            logger.error(f"JSON decode error: {e}")
            logger.emit_training_object(
                "vlm.parse_error",
                {"error": str(e), "raw": result},
                attributes={"newagent.phase": "vlm_parse_error", "newagent.model": self.model},
            )
            return {"error": "Invalid JSON response", "raw": result}

    def _build_openai_messages(
        self,
        messages: List[Dict[str, Any]],
        images: Optional[List[str]],
    ) -> List[Dict[str, Any]]:
        image_items = []
        for image_path in images or []:
            data_url = self._image_to_data_url(image_path)
            if data_url:
                image_items.append({"type": "image_url", "image_url": {"url": data_url}})

        openai_messages = []
        images_attached = False
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")

            if role == "user" and image_items and not images_attached:
                content_items = list(image_items)
                images_attached = True
                if isinstance(content, list):
                    content_items.extend(content)
                else:
                    content_items.append({"type": "text", "text": str(content)})
                openai_messages.append({"role": role, "content": content_items})
            elif isinstance(content, list):
                openai_messages.append({"role": role, "content": content})
            else:
                openai_messages.append({"role": role, "content": str(content)})

        if image_items and not images_attached:
            openai_messages.append({"role": "user", "content": image_items})

        return openai_messages

    def _chat_openai_compatible(
        self,
        messages: List[Dict[str, Any]],
        images: Optional[List[str]],
        response_format: str,
    ) -> Any:
        payload = {
            "model": self.model,
            "messages": self._build_openai_messages(messages, images),
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }
        if response_format == "json":
            payload["response_format"] = {"type": "json_object"}

        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
        )

        if response.status_code != 200:
            error_msg = f"VLM API error: {response.status_code} - {response.text}"
            logger.error(error_msg)
            logger.emit_training_object(
                "vlm.error",
                {"error": error_msg},
                attributes={"newagent.phase": "vlm_error", "newagent.model": self.model},
            )
            return {"error": error_msg} if response_format == "json" else error_msg

        data = response.json()
        result = data["choices"][0]["message"]["content"]
        logger.debug(f"VLM response received: {len(result)} chars")
        logger.emit_training_object(
            "vlm.response",
            {"model": self.model, "result": result, "response_format": response_format},
            attributes={"newagent.phase": "vlm_response", "newagent.model": self.model},
        )
        return self._parse_response(result, response_format)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        images: Optional[List[str]] = None,
        response_format: str = "text",
    ) -> Any:
        """与VLM对话

        Args:
            messages: 消息列表 [{"role": "user", "content": "..."}]
            images: 图像路径列表（可选）
            response_format: 响应格式 "text" 或 "json"

        Returns:
            VLM的响应（文本或JSON）
        """
        logger.emit_training_object(
            "vlm.request",
            {
                "model": self.model,
                "messages": messages,
                "images": images or [],
                "response_format": response_format,
            },
            attributes={"newagent.phase": "vlm_request", "newagent.model": self.model},
        )

        if not self.available:
            error_msg = f"VLM unavailable: {self.unavailable_reason}"
            logger.error(error_msg)
            logger.emit_training_object(
                "vlm.error",
                {"error": error_msg},
                attributes={"newagent.phase": "vlm_error", "newagent.model": self.model},
            )
            return {"error": error_msg} if response_format == "json" else error_msg

        try:
            if self.provider in {"openai", "openai-compatible", "vllm"}:
                return self._chat_openai_compatible(messages, images, response_format)

            content = []

            if images:
                for image_path in images:
                    if Path(image_path).exists():
                        content.append({"image": f"file://{Path(image_path).absolute()}"})
                    else:
                        logger.warning(f"Image not found: {image_path}")

            for msg in messages:
                if msg["role"] == "user":
                    content.append({"text": msg["content"]})

            logger.debug(f"Calling VLM API with {len(content)} content items")

            response = MultiModalConversation.call(
                model=self.model,
                messages=[{"role": "user", "content": content}],
                max_length=self.max_tokens,
                temperature=self.temperature,
            )

            if response.status_code == 200:
                result = response.output.choices[0].message.content[0]["text"]
                logger.debug(f"VLM response received: {len(result)} chars")
                logger.emit_training_object(
                    "vlm.response",
                    {"model": self.model, "result": result, "response_format": response_format},
                    attributes={"newagent.phase": "vlm_response", "newagent.model": self.model},
                )

                return self._parse_response(result, response_format)

            error_msg = f"VLM API error: {response.status_code} - {response.message}"
            logger.error(error_msg)
            logger.emit_training_object(
                "vlm.error",
                {"error": error_msg},
                attributes={"newagent.phase": "vlm_error", "newagent.model": self.model},
            )
            return {"error": error_msg} if response_format == "json" else error_msg

        except Exception as e:
            logger.error(f"VLM chat failed: {str(e)}", exc_info=True)
            logger.emit_training_object(
                "vlm.exception",
                {"error": str(e)},
                attributes={"newagent.phase": "vlm_exception", "newagent.model": self.model},
            )
            return {"error": str(e)} if response_format == "json" else str(e)

    def perceive(self, screenshot_path: str, dom_hint: Optional[str] = None) -> str:
        """视觉感知（简化接口）

        Args:
            screenshot_path: 截图路径
            dom_hint: DOM提示信息

        Returns:
            视觉理解结果
        """
        prompts_path = self.newagent_dir / "config" / "prompts.yaml"
        with open(prompts_path, "r", encoding="utf-8") as f:
            prompts = yaml.safe_load(f)

        prompt = prompts["perception_prompt"]
        if dom_hint:
            prompt += f"\n\n[DOM Hint]: {dom_hint}"

        return self.chat(
            messages=[{"role": "user", "content": prompt}], images=[screenshot_path]
        )

    def reason(self, understanding: str, goal: str, skills: List[str]) -> Dict:
        """推理决策（简化接口）"""
        prompts_path = self.newagent_dir / "config" / "prompts.yaml"
        with open(prompts_path, "r", encoding="utf-8") as f:
            prompts = yaml.safe_load(f)

        skills_desc = "\n".join(skills)
        prompt = prompts["reasoning_prompt"].format(
            understanding=understanding, goal=goal, skills=skills_desc
        )

        return self.chat(
            messages=[{"role": "user", "content": prompt}], response_format="json"
        )

    def plan(self, task: str, context: Dict, experience: List[Dict]) -> Dict:
        """任务规划（简化接口）"""
        prompts_path = self.newagent_dir / "config" / "prompts.yaml"
        with open(prompts_path, "r", encoding="utf-8") as f:
            prompts = yaml.safe_load(f)

        import json

        prompt = prompts["planning_prompt"].format(
            task=task,
            context=json.dumps(context, ensure_ascii=False),
            experience=json.dumps(experience, ensure_ascii=False)
        )

        return self.chat(
            messages=[{"role": "user", "content": prompt}], response_format="json"
        )
