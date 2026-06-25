"""Trajectory memory and replay for OpenHarmony GUI-agent tasks."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping


SUPPORTED_REPLAY_ACTIONS = {
    "click",
    "tap",
    "long_press",
    "long_click",
    "longclick",
    "double_tap",
    "double_click",
    "doubleclick",
    "type",
    "input",
    "set_text",
    "input_text",
    "clear_text",
    "swipe",
    "scroll",
    "back",
    "home",
    "open",
    "start_app",
    "launch",
    "open_app",
    "wait",
}

TEXT_REPLAY_ACTIONS = {
    "type",
    "input",
    "set_text",
    "input_text",
}

DOMAIN_RE = re.compile(r"\b(?:https?://)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}(?:/[^\s]*)?", re.I)
SEARCH_HINT_RE = re.compile(r"\b(search|query|look\s+up|find)\b", re.I)


def normalize_task(task: str) -> str:
    return " ".join(task.strip().lower().split())


def task_key(task: str) -> str:
    return hashlib.sha1(normalize_task(task).encode("utf-8")).hexdigest()[:16]


def validate_actions_for_task(task: str, actions: list[Mapping[str, Any]]) -> str | None:
    if not actions:
        return "no replayable actions"

    required_texts = _required_input_texts(task)
    if not required_texts:
        return None

    for required_text in required_texts:
        matching_input_index = next(
            (
                index
                for index, action in enumerate(actions)
                if str(action.get("type", "")).lower() in TEXT_REPLAY_ACTIONS
                and required_text in str(action.get("text", "")).lower()
            ),
            -1,
        )
        if matching_input_index < 0:
            return f"missing required input text for replay: {required_text}"
        if not any(str(action.get("type", "")).lower() == "clear_text" for action in actions[:matching_input_index]):
            return f"missing clear_text before input for replay: {required_text}"
    return None


def _required_input_texts(task: str) -> list[str]:
    normalized = normalize_task(task)
    domains = [_clean_required_text(match.group(0)) for match in DOMAIN_RE.finditer(normalized)]
    domains = [domain for domain in domains if domain]
    if domains:
        return domains
    if SEARCH_HINT_RE.search(normalized):
        return [""]
    return []


def _clean_required_text(value: str) -> str:
    return value.lower().removeprefix("http://").removeprefix("https://").rstrip(".,;:!?)]}")


@dataclass(frozen=True)
class ReplayResult:
    status: str
    action_count: int
    memory_path: Path | None = None
    error: str | None = None
    elapsed_seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "status": self.status,
            "action_count": self.action_count,
            "elapsed_seconds": self.elapsed_seconds,
        }
        if self.memory_path:
            data["memory_path"] = str(self.memory_path)
        if self.error:
            data["error"] = self.error
        return data


class TrajectoryMemoryStore:
    """Task-level trajectory cache inspired by Agent RR / Experience Memory.

    Memory is intentionally framework-neutral: it stores only normalized task
    text plus executable primitive actions, so MobiAgent remains untouched.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path = self.root / "index.json"

    def memory_path(self, task: str) -> Path:
        return self.root / f"{task_key(task)}.json"

    def load(self, task: str) -> dict[str, Any] | None:
        path = self.memory_path(task)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def record_replay_result(self, task: str, *, success: bool, error: str | None = None) -> Path | None:
        path = self.memory_path(task)
        if not path.exists():
            return None

        memory = json.loads(path.read_text(encoding="utf-8"))
        now = datetime.now().isoformat(timespec="seconds")
        memory["last_replayed_at"] = now
        memory["replay_success_count"] = int(memory.get("replay_success_count", 0)) + (1 if success else 0)
        memory["replay_failure_count"] = int(memory.get("replay_failure_count", 0)) + (0 if success else 1)
        if error:
            memory["last_replay_error"] = error
        elif "last_replay_error" in memory:
            memory.pop("last_replay_error")

        path.write_text(json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8")
        self._update_index(task, path, len(memory.get("actions", [])), now)
        return path

    def save_from_actions_file(self, task: str, actions_path: str | Path, *, source_run_dir: str | Path) -> Path | None:
        data = json.loads(Path(actions_path).read_text(encoding="utf-8"))
        if data.get("status") != "success":
            return None

        actions = [self._normalize_action(action) for action in data.get("actions", [])]
        actions = [action for action in actions if action and action["type"] in SUPPORTED_REPLAY_ACTIONS]
        validation_error = validate_actions_for_task(task, actions)
        if validation_error:
            return None

        now = datetime.now().isoformat(timespec="seconds")
        memory = {
            "version": 1,
            "task": task,
            "normalized_task": normalize_task(task),
            "task_key": task_key(task),
            "device_type": data.get("device_type", "Harmony"),
            "source_run_dir": str(source_run_dir),
            "created_at": now,
            "updated_at": now,
            "success_count": 1,
            "actions": actions,
        }

        path = self.memory_path(task)
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))
            memory["created_at"] = existing.get("created_at", now)
            memory["success_count"] = int(existing.get("success_count", 0)) + 1

        path.write_text(json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8")
        self._update_index(task, path, len(actions), now)
        return path

    def _update_index(self, task: str, path: Path, action_count: int, updated_at: str) -> None:
        if self.index_path.exists():
            index = json.loads(self.index_path.read_text(encoding="utf-8"))
        else:
            index = {"version": 1, "items": []}

        key = task_key(task)
        items = [item for item in index.get("items", []) if item.get("task_key") != key]
        items.append(
            {
                "task": task,
                "normalized_task": normalize_task(task),
                "task_key": key,
                "path": str(path),
                "action_count": action_count,
                "updated_at": updated_at,
            }
        )
        index["items"] = sorted(items, key=lambda item: item["updated_at"], reverse=True)
        self.index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _normalize_action(action: Mapping[str, Any]) -> dict[str, Any] | None:
        action_type = str(action.get("type", "")).lower()
        if not action_type:
            return None

        replay_action = {key: value for key, value in action.items() if key not in {"action_index", "reasoning"}}
        replay_action["type"] = action_type
        if "reasoning" in action:
            replay_action["reasoning"] = action["reasoning"]
        return replay_action


class TrajectoryReplayer:
    def __init__(self, device, action_delay: float = 0.2):
        self.device = device
        self.action_delay = action_delay

    def replay(self, memory: Mapping[str, Any], memory_path: str | Path | None = None) -> ReplayResult:
        started = time.monotonic()
        actions = list(memory.get("actions", []))
        try:
            for action in actions:
                self.perform(action)
                time.sleep(self.action_delay)
        except Exception as exc:
            return ReplayResult(
                status="error",
                action_count=len(actions),
                memory_path=Path(memory_path) if memory_path else None,
                error=str(exc),
                elapsed_seconds=time.monotonic() - started,
            )

        return ReplayResult(
            status="success",
            action_count=len(actions),
            memory_path=Path(memory_path) if memory_path else None,
            elapsed_seconds=time.monotonic() - started,
        )

    def perform(self, action: Mapping[str, Any]) -> None:
        action_type = str(action.get("type", "")).lower()

        if action_type in {"click", "tap"}:
            x, y = self._point(action)
            self.device.click(x, y)
        elif action_type in {"long_press", "long_click", "longclick"}:
            x, y = self._point(action)
            self.device.long_click(x, y)
        elif action_type in {"double_tap", "double_click", "doubleclick"}:
            x, y = self._point(action)
            self.device.double_click(x, y)
        elif action_type in {"type", "input", "set_text", "input_text"}:
            self.device.input(str(action.get("text", "")))
            self.device.keyevent("ENTER")
        elif action_type == "clear_text":
            max_chars = int(action.get("max_chars", action.get("maxChars", 80)))
            if hasattr(self.device, "clear_text"):
                self.device.clear_text(max_chars=max_chars)
            else:
                for _ in range(max(1, min(max_chars, 200))):
                    self.device.keyevent("DEL")
                    self.device.keyevent("FORWARD_DEL")
        elif action_type in {"swipe", "scroll"}:
            if "direction" in action:
                self.device.swipe(str(action["direction"]), float(action.get("scale", 0.5)))
            elif "start_coordinate" in action and "end_coordinate" in action:
                start = action["start_coordinate"]
                end = action["end_coordinate"]
                self.device.swipe_with_coords(start[0], start[1], end[0], end[1])
            elif "points" in action and len(action["points"]) == 4:
                x1, y1, x2, y2 = action["points"]
                self.device.swipe_with_coords(x1, y1, x2, y2)
            else:
                raise ValueError("Replay swipe action is missing coordinates")
        elif action_type == "back":
            self.device.keyevent("BACK")
        elif action_type == "home":
            self.device.keyevent("HOME")
        elif action_type in {"open", "start_app", "launch", "open_app"}:
            app_name = action.get("app_name")
            package_name = action.get("package_name")
            if app_name:
                self.device.start_app(str(app_name))
            elif package_name:
                self.device.app_start(str(package_name))
            else:
                raise ValueError("Replay open_app action is missing app_name/package_name")
        elif action_type == "wait":
            time.sleep(float(action.get("seconds", 1)))
        else:
            raise ValueError(f"Unsupported replay action type: {action_type}")

    @staticmethod
    def _point(action: Mapping[str, Any]) -> tuple[Any, Any]:
        if "coordinate" in action:
            return action["coordinate"][0], action["coordinate"][1]
        if "position_x" in action and "position_y" in action:
            return action["position_x"], action["position_y"]
        if "points" in action and len(action["points"]) >= 2:
            return action["points"][0], action["points"][1]
        raise ValueError("Replay click action is missing coordinates")
