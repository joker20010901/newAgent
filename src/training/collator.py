from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from PIL import Image


class QwenVLActionCollator:
    def __init__(self, processor, max_length: int = 2048):
        self.processor = processor
        self.max_length = max_length

    def _load_image(self, image_ref: str):
        if not image_ref:
            raise ValueError("样本缺少 image 字段，当前训练要求每条样本有截图路径。")
        if image_ref.startswith("http://") or image_ref.startswith("https://"):
            return image_ref
        p = Path(image_ref)
        if not p.exists():
            raise FileNotFoundError(f"找不到图片: {image_ref}")
        img = Image.open(p).convert("RGB")
        return img

    def __call__(self, features: List[Dict[str, Any]]) -> Dict[str, Any]:
        full_texts: List[str] = []
        prompt_texts: List[str] = []
        images: List[Any] = []

        for item in features:
            image_obj = self._load_image(item["image"])
            user_content = [
                {"type": "image", "image": image_obj},
                {"type": "text", "text": item["prompt_text"]},
            ]

            prompt_messages = [{"role": "user", "content": user_content}]
            full_messages = prompt_messages + [{"role": "assistant", "content": item["target_text"]}]

            prompt_text = self.processor.apply_chat_template(
                prompt_messages,
                tokenize=False,
                add_generation_prompt=True,
            )
            full_text = self.processor.apply_chat_template(
                full_messages,
                tokenize=False,
                add_generation_prompt=False,
            )

            prompt_texts.append(prompt_text)
            full_texts.append(full_text)
            images.append(image_obj)

        full_batch = self.processor(
            text=full_texts,
            images=images,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=self.max_length,
        )
        prompt_batch = self.processor(
            text=prompt_texts,
            images=images,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=self.max_length,
        )

        labels = full_batch["input_ids"].clone()
        prompt_lengths = prompt_batch["attention_mask"].sum(dim=-1).tolist()

        for i, prompt_len in enumerate(prompt_lengths):
            labels[i, : int(prompt_len)] = -100

        labels[full_batch["attention_mask"] == 0] = -100
        full_batch["labels"] = labels
        return full_batch
