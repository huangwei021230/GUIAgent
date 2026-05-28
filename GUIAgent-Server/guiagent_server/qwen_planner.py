"""Qwen multimodal planner for OpenHarmony local-agent screenshots."""

from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI

from .config import settings
from .protocol import AgentCommand, Screenshot, fallback_command


SYSTEM_PROMPT = """You are the planner for an OpenHarmony GUI agent.
You receive a screenshot from an OpenHarmony local agent app and must choose exactly one next action.
Return only valid JSON, without markdown fences or extra text.

Allowed actions:
- screenshot: {"action":"screenshot","params":{"scope":"global_ui"}}
- start_app: {"action":"start_app","params":{"bundleName":"...", "abilityName":"EntryAbility"}}
- wait: {"action":"wait","params":{"milliseconds":1000}}
- ping: {"action":"ping","params":{}}
- click: {"action":"click","params":{"x":540,"y":1200}}
- long_click: {"action":"long_click","params":{"x":540,"y":1200,"durationMs":700}}
- swipe: {"action":"swipe","params":{"startX":540,"startY":1600,"endX":540,"endY":500,"durationMs":800}}
- input: {"action":"input","params":{"text":"ASCII text without spaces"}}
- back: {"action":"back","params":{}}
- home: {"action":"home","params":{}}

Coordinates must be absolute pixels in the screenshot coordinate system.
The current OpenHarmony local agent can execute click, long_click, swipe, input, back, and home through its on-device local executor.
Do not choose install or uninstall; uninstall workflows should be completed through GUI actions such as long_click and confirmation clicks.
If the task requires text input, use English ASCII and avoid spaces.
"""


class QwenPlanner:
    def __init__(self) -> None:
        if not settings.dashscope_api_key:
            raise RuntimeError("DASHSCOPE_API_KEY is required for Qwen planning.")
        self.client = OpenAI(api_key=settings.dashscope_api_key, base_url=settings.dashscope_base_url)

    def plan(self, task: str, screenshot: Screenshot, history: list[dict[str, Any]]) -> AgentCommand:
        if screenshot.status != "ok" or not screenshot.base64:
            return fallback_command(f"screenshot unavailable: {screenshot.status}")
        image_url = f"data:{screenshot.mime};base64,{screenshot.base64}"
        history_text = json.dumps(history[-6:], ensure_ascii=False)
        user_text = (
            f"Task: {task}\n"
            f"Screenshot scope: {screenshot.scope}, size: {screenshot.width}x{screenshot.height}\n"
            f"Recent history: {history_text}\n"
            "Choose the next action as JSON."
        )
        completion = self.client.chat.completions.create(
            model=settings.qwen_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_url}},
                        {"type": "text", "text": user_text},
                    ],
                },
            ],
            temperature=0,
        )
        content = completion.choices[0].message.content or ""
        return parse_command(content)


def parse_command(text: str) -> AgentCommand:
    data = parse_json_object(text)
    action = str(data.get("action", "wait"))
    params = data.get("params")
    if not isinstance(params, dict):
        params = {}
    allowed = {"screenshot", "click", "long_click", "swipe", "input", "back", "home", "start_app", "wait", "ping"}
    if action not in allowed:
        return fallback_command(f"unsupported model action: {action}")
    return AgentCommand(action=action, params=params)  # type: ignore[arg-type]


def parse_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.S)
        if not match:
            raise
        parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("model output is not a JSON object")
    return parsed
