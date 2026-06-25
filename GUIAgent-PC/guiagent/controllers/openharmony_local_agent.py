"""OpenHarmony controller backend that talks to the on-device local agent.

The controller exposes the same primitive surface as the HDC controller, but
commands are delivered over the server's WebSocket connection instead of HDC.
"""

from __future__ import annotations

import asyncio
import base64
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping
from uuid import uuid4


class LocalAgentConnectionError(RuntimeError):
    """Raised when the OpenHarmony local agent is unavailable."""


class LocalAgentCommandError(RuntimeError):
    """Raised when the OpenHarmony local agent reports a failed action."""


CommandSender = Callable[[dict[str, Any]], Awaitable[None]]


DEFAULT_APP_PACKAGES = {
    "设置": "com.ohos.settings",
    "settings": "com.ohos.settings",
    "Settings": "com.ohos.settings",
    "浏览器": "org.ohos.browser.cm",
    "browser": "org.ohos.browser.cm",
    "Browser": "org.ohos.browser.cm",
    "天气": "com.huawei.hmsapp.totemweather",
    "weather": "com.huawei.hmsapp.totemweather",
    "图库": "com.ohos.photos",
    "photos": "com.ohos.photos",
    "日历": "com.ohos.calendar",
    "calendar": "com.ohos.calendar",
    "文件管理": "com.ohos.UserFile.ExternalFileManager",
    "files": "com.ohos.UserFile.ExternalFileManager",
    "信息": "com.ohos.mms",
    "messages": "com.ohos.mms",
    "备忘录": "com.ohos.note",
    "notes": "com.ohos.note",
}

DEFAULT_APP_ABILITIES = {
    "com.ohos.settings": "com.ohos.settings.MainAbility",
    "org.ohos.browser.cm": "MainAbility",
    "com.huawei.hmos.browser": "MainAbility",
}


@dataclass
class _PendingCommand:
    event: threading.Event = field(default_factory=threading.Event)
    result: dict[str, Any] | None = None


@dataclass
class OpenHarmonyLocalAgentController:
    """PC-side controller for an OpenHarmony on-device local agent."""

    command_timeout: float = 30
    action_delay: float = 0.5
    app_packages: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_APP_PACKAGES))
    app_abilities: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_APP_ABILITIES))
    screen_size: tuple[int, int] | None = None
    default_ability: str = "MainAbility"
    _loop: asyncio.AbstractEventLoop | None = field(default=None, init=False, repr=False)
    _sender: CommandSender | None = field(default=None, init=False, repr=False)
    _pending: dict[str, _PendingCommand] = field(default_factory=dict, init=False, repr=False)
    _pending_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _last_point: tuple[int, int] | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        timeout = os.environ.get("GUIAGENT_LOCAL_AGENT_TIMEOUT")
        if timeout:
            self.command_timeout = float(timeout)

    @property
    def connected(self) -> bool:
        return self._loop is not None and self._sender is not None

    def attach(self, loop: asyncio.AbstractEventLoop, sender: CommandSender) -> None:
        self._loop = loop
        self._sender = sender

    def detach(self) -> None:
        self._loop = None
        self._sender = None
        with self._pending_lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for item in pending:
            item.result = {
                "ok": False,
                "message": "OpenHarmony local agent disconnected",
                "data": {},
            }
            item.event.set()

    def handle_result(self, message: dict[str, Any]) -> None:
        command_id = str(message.get("id", ""))
        payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
        if message.get("type") == "error":
            payload = {
                "ok": False,
                "message": str(payload.get("error", "OpenHarmony local agent returned error")),
                "data": payload,
            }
        with self._pending_lock:
            pending = self._pending.pop(command_id, None)
        if pending is None:
            return
        pending.result = payload
        pending.event.set()

    def screenshot(self, local_path: str | os.PathLike[str]) -> Path:
        result = self._execute("screenshot", {"scope": "global_ui"}, timeout=max(self.command_timeout, 60))
        data = result.get("data") if isinstance(result.get("data"), dict) else {}
        encoded = data.get("base64")
        if not isinstance(encoded, str) or not encoded:
            raise LocalAgentCommandError(f"screenshot result has no base64 image: {result}")

        local = Path(local_path)
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(base64.b64decode(encoded))
        width = data.get("width")
        height = data.get("height")
        if isinstance(width, int) and isinstance(height, int):
            self.screen_size = (width, height)
        return local

    def click(self, x: float, y: float) -> None:
        x, y = self.absolute_point(x, y)
        self._execute("click", {"x": x, "y": y})
        self._last_point = (x, y)
        time.sleep(self.action_delay)

    def long_click(self, x: float, y: float) -> None:
        x, y = self.absolute_point(x, y)
        self._execute("long_click", {"x": x, "y": y, "durationMs": 700})
        self._last_point = (x, y)
        time.sleep(self.action_delay)

    def double_click(self, x: float, y: float) -> None:
        x, y = self.absolute_point(x, y)
        self.click(x, y)
        self.click(x, y)

    def input_text(self, text: str) -> None:
        self._validate_input_text(text)
        params: dict[str, Any] = {"text": text}
        if self._last_point:
            params["x"], params["y"] = self._last_point
        self._execute("input", params)
        time.sleep(self.action_delay)

    def clear_text(self, max_chars: int = 80) -> None:
        safe_max_chars = max(1, min(int(max_chars), 200))
        params: dict[str, Any] = {"maxChars": safe_max_chars}
        if self._last_point:
            params["x"], params["y"] = self._last_point
        try:
            self._execute("clear_text", params)
        except LocalAgentCommandError as exc:
            if "unsupported action" not in str(exc):
                raise
            if self._last_point:
                self._execute("click", {"x": self._last_point[0], "y": self._last_point[1]})
            for _ in range(safe_max_chars):
                self._execute("keyevent", {"key": "DEL", "keyCode": 2055})
                self._execute("keyevent", {"key": "FORWARD_DEL", "keyCode": 2071})
        time.sleep(min(self.action_delay, 0.3))

    def swipe(self, direction: str, scale: float = 0.5) -> None:
        width, height = self.get_screen_size()
        cx, cy = width // 2, height // 2
        dx, dy = int(width * scale / 2), int(height * scale / 2)
        direction = direction.lower()
        if direction == "up":
            self.swipe_with_coords(cx, cy + dy, cx, cy - dy)
        elif direction == "down":
            self.swipe_with_coords(cx, cy - dy, cx, cy + dy)
        elif direction == "left":
            self.swipe_with_coords(cx + dx, cy, cx - dx, cy)
        elif direction == "right":
            self.swipe_with_coords(cx - dx, cy, cx + dx, cy)
        else:
            raise ValueError(f"Unsupported swipe direction: {direction}")

    def swipe_with_coords(self, start_x: float, start_y: float, end_x: float, end_y: float, duration_ms: int = 600) -> None:
        start_x, start_y = self.absolute_point(start_x, start_y)
        end_x, end_y = self.absolute_point(end_x, end_y)
        self._execute(
            "swipe",
            {
                "startX": start_x,
                "startY": start_y,
                "endX": end_x,
                "endY": end_y,
                "speed": duration_ms,
            },
        )
        self._last_point = (end_x, end_y)
        time.sleep(self.action_delay)

    def keyevent(self, key: str | int) -> None:
        normalized = str(key).upper()
        if normalized in {"BACK", "4"}:
            self.back()
            return
        if normalized in {"HOME", "3"}:
            self.home()
            return
        key_code = self._key_code(normalized)
        if key_code <= 0:
            raise ValueError(f"Unsupported local-agent keyevent: {key}")
        self._execute("keyevent", {"key": normalized, "keyCode": key_code})
        time.sleep(min(self.action_delay, 0.3))

    def back(self) -> None:
        self._execute("back", {})
        time.sleep(min(self.action_delay, 0.3))

    def home(self) -> None:
        self._execute("home", {})
        time.sleep(min(self.action_delay, 0.3))

    def start_app(self, app_or_bundle: str) -> None:
        bundle = self.resolve_app_bundle(app_or_bundle)
        self.app_start(bundle)

    def app_start(self, bundle_name: str, ability_name: str | None = None) -> None:
        params = {"bundleName": bundle_name}
        ability = ability_name or self.app_abilities.get(bundle_name) or self.default_ability
        if ability:
            params["abilityName"] = ability
        self._execute("start_app", params, timeout=max(self.command_timeout, 45))
        time.sleep(1.5)

    def app_stop(self, bundle_name: str) -> None:
        raise NotImplementedError("app_stop is not exposed by the OpenHarmony local-agent protocol yet")

    def dump_hierarchy(self) -> str:
        return "{}"

    def resolve_app_bundle(self, app_or_bundle: str) -> str:
        return self.app_packages.get(app_or_bundle, app_or_bundle)

    def get_screen_size(self) -> tuple[int, int]:
        return self.screen_size or (1080, 2340)

    def absolute_point(self, x: float, y: float) -> tuple[int, int]:
        if 0 <= float(x) <= 1 and 0 <= float(y) <= 1:
            width, height = self.get_screen_size()
            return int(float(x) * width), int(float(y) * height)
        return int(x), int(y)

    @staticmethod
    def _validate_input_text(text: str) -> None:
        if not text:
            return
        if not text.isascii():
            raise ValueError("OpenHarmony local-agent input only supports English/ASCII text with the current IME.")
        if any(char.isspace() for char in text):
            raise ValueError("OpenHarmony local-agent input does not support spaces reliably with the current IME.")

    @staticmethod
    def _key_code(key: str) -> int:
        if key in {"ENTER", "KEYCODE_ENTER"}:
            return 2054
        if key in {"DEL", "DELETE", "BACKSPACE", "KEYCODE_DEL"}:
            return 2055
        if key in {"FORWARD_DEL", "KEYCODE_FORWARD_DEL"}:
            return 2071
        return 0

    def _execute(self, action: str, params: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        if not self._loop or not self._sender:
            raise LocalAgentConnectionError("OpenHarmony local agent is not connected")

        command_id = f"cmd-{uuid4().hex[:12]}"
        command = {
            "type": "command",
            "id": command_id,
            "action": action,
            "params": params,
        }
        pending = _PendingCommand()
        with self._pending_lock:
            self._pending[command_id] = pending

        future = asyncio.run_coroutine_threadsafe(self._sender(command), self._loop)
        try:
            future.result(timeout=timeout or self.command_timeout)
            if not pending.event.wait(timeout=timeout or self.command_timeout):
                raise TimeoutError(f"Timed out waiting for local-agent action: {action}")
        except Exception:
            with self._pending_lock:
                self._pending.pop(command_id, None)
            raise

        result = pending.result or {}
        if not result.get("ok"):
            raise LocalAgentCommandError(str(result.get("message", result)))
        return result
