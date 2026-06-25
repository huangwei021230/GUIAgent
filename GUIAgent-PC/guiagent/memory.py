"""Trajectory memory and replay for OpenHarmony GUI-agent tasks."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from math import sqrt
from pathlib import Path
from typing import Any, Mapping, Protocol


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

POINTER_REPLAY_ACTIONS = {
    "click",
    "tap",
    "long_press",
    "long_click",
    "longclick",
    "double_tap",
    "double_click",
    "doubleclick",
    "swipe",
    "scroll",
}

DOMAIN_RE = re.compile(r"\b(?:https?://)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}(?:/[^\s]*)?", re.I)
SEARCH_HINT_RE = re.compile(r"\b(search|query|look\s+up|find)\b", re.I)
WLAN_HINT_RE = re.compile(r"\b(wlan|wi-?fi|wifi)\b", re.I)
TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[a-z0-9]+)*|[\u4e00-\u9fff]", re.I)


class MemoryMatchMode(str, Enum):
    EXACT = "exact"
    FUZZY = "fuzzy"

    @classmethod
    def parse(cls, value: str | None) -> "MemoryMatchMode":
        normalized = str(value or cls.EXACT.value).strip().lower()
        for mode in cls:
            if normalized == mode.value:
                return mode
        raise ValueError(f"Unsupported memory match mode: {value}")


class ReplayLevel(str, Enum):
    ALL = "all"
    REASONING = "reasoning"

    @classmethod
    def parse(cls, value: str | None) -> "ReplayLevel":
        normalized = str(value or cls.ALL.value).strip().lower()
        for level in cls:
            if normalized == level.value:
                return level
        raise ValueError(f"Unsupported replay level: {value}")


@dataclass(frozen=True)
class GroundingDecision:
    coordinate: tuple[Any, Any] | None = None
    skip: bool = False
    reason: str | None = None


class ActionGrounder(Protocol):
    def ground(
        self, action: Mapping[str, Any], screenshot_path: Path | None = None
    ) -> tuple[Any, Any] | GroundingDecision | None:
        """Return a fresh absolute click coordinate for a cached reasoning action."""


def normalize_task(task: str) -> str:
    return " ".join(task.strip().lower().split())


def task_key(task: str) -> str:
    return hashlib.sha1(normalize_task(task).encode("utf-8")).hexdigest()[:16]


def task_tokens(task: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(canonical_task_text(task))]


def canonical_task_text(task: str) -> str:
    normalized = normalize_task(task)
    normalized = re.sub(r"\bwi[\s-]?fi\b", "wlan", normalized, flags=re.I)
    normalized = re.sub(r"\bwireless\b", "wlan", normalized, flags=re.I)
    return normalized


def _domain_tokens(task: str) -> set[str]:
    return {_clean_required_text(match.group(0)) for match in DOMAIN_RE.finditer(normalize_task(task))}


class HashingTaskEmbedder:
    """Small dependency-free task embedder for fuzzy trajectory retrieval."""

    def __init__(self, dimensions: int = 64):
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in task_tokens(text):
            digest = hashlib.sha1(token.encode("utf-8")).hexdigest()
            vector[int(digest[:8], 16) % self.dimensions] += 1.0
        return vector


class LexicalTaskReranker:
    """Reranks fuzzy memory candidates with explicit task-token evidence."""

    def score(self, query: str, candidate: str, *, embedding_score: float = 0.0) -> float:
        query_tokens = set(task_tokens(query))
        candidate_tokens = set(task_tokens(candidate))
        if not query_tokens or not candidate_tokens:
            return 0.0

        overlap = len(query_tokens & candidate_tokens) / max(1, len(query_tokens | candidate_tokens))
        containment = len(query_tokens & candidate_tokens) / max(1, len(query_tokens))
        domain_score = self._domain_score(query, candidate)
        return min(1.0, (0.45 * embedding_score) + (0.35 * overlap) + (0.15 * containment) + (0.05 * domain_score))

    @staticmethod
    def _domain_score(query: str, candidate: str) -> float:
        query_domains = _domain_tokens(query)
        candidate_domains = _domain_tokens(candidate)
        if not query_domains:
            return 0.0
        return 1.0 if query_domains.issubset(candidate_domains) else 0.0


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = sqrt(sum(a * a for a in left))
    right_norm = sqrt(sum(b * b for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return numerator / (left_norm * right_norm)


def validate_actions_for_task(task: str, actions: list[Mapping[str, Any]]) -> str | None:
    if not actions:
        return "no replayable actions"

    navigation_error = _validate_navigation_actions(task, actions)
    if navigation_error:
        return navigation_error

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


def _validate_navigation_actions(task: str, actions: list[Mapping[str, Any]]) -> str | None:
    normalized = normalize_task(task)
    if not WLAN_HINT_RE.search(normalized):
        return None

    has_settings_open = any(
        str(action.get("type", "")).lower() in {"open", "start_app", "launch", "open_app"}
        and str(action.get("app_name", action.get("package_name", ""))).lower() in {"settings", "com.ohos.settings"}
        for action in actions
    )
    has_navigation = any(str(action.get("type", "")).lower() in POINTER_REPLAY_ACTIONS for action in actions)
    if has_settings_open and not has_navigation:
        return "missing navigation action for WLAN settings replay"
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
class MemoryMatch:
    memory: dict[str, Any]
    path: Path
    match_mode: str
    score: float
    rerank_score: float
    matched_task: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "match_mode": self.match_mode,
            "score": self.score,
            "rerank_score": self.rerank_score,
            "matched_task": self.matched_task,
            "reason": self.reason,
            "memory_path": str(self.path),
        }


@dataclass(frozen=True)
class ReplayResult:
    status: str
    action_count: int
    memory_path: Path | None = None
    error: str | None = None
    elapsed_seconds: float = 0.0
    replay_level: str = ReplayLevel.ALL.value
    grounded_actions: int = 0
    skipped_actions: int = 0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "status": self.status,
            "action_count": self.action_count,
            "elapsed_seconds": self.elapsed_seconds,
            "replay_level": self.replay_level,
            "grounded_actions": self.grounded_actions,
            "skipped_actions": self.skipped_actions,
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
        self.embedder = HashingTaskEmbedder()
        self.reranker = LexicalTaskReranker()

    def memory_path(self, task: str) -> Path:
        return self.root / f"{task_key(task)}.json"

    def load(self, task: str) -> dict[str, Any] | None:
        path = self.memory_path(task)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def find(
        self,
        task: str,
        *,
        match_mode: str = MemoryMatchMode.EXACT.value,
        embedding_threshold: float = 0.45,
        rerank_threshold: float = 0.50,
        max_candidates: int = 5,
    ) -> MemoryMatch | None:
        mode = MemoryMatchMode.parse(match_mode)
        exact_path = self.memory_path(task)
        if exact_path.exists():
            memory = json.loads(exact_path.read_text(encoding="utf-8"))
            return MemoryMatch(
                memory=memory,
                path=exact_path,
                match_mode=MemoryMatchMode.EXACT.value,
                score=1.0,
                rerank_score=1.0,
                matched_task=str(memory.get("task", task)),
                reason="normalized task key matched",
            )
        if mode is MemoryMatchMode.EXACT:
            return None
        return self._find_fuzzy(
            task,
            embedding_threshold=embedding_threshold,
            rerank_threshold=rerank_threshold,
            max_candidates=max_candidates,
        )

    def record_replay_result(
        self,
        task: str,
        *,
        success: bool,
        error: str | None = None,
        memory_path: str | Path | None = None,
    ) -> Path | None:
        path = Path(memory_path) if memory_path else self.memory_path(task)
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
        self._update_index(str(memory.get("task", task)), path, len(memory.get("actions", [])), now)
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
            "keywords": task_tokens(task),
            "embedding": self.embedder.embed(task),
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
                "keywords": task_tokens(task),
                "embedding": self.embedder.embed(task),
                "action_count": action_count,
                "updated_at": updated_at,
            }
        )
        index["items"] = sorted(items, key=lambda item: item["updated_at"], reverse=True)
        self.index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")

    def _find_fuzzy(
        self,
        task: str,
        *,
        embedding_threshold: float,
        rerank_threshold: float,
        max_candidates: int,
    ) -> MemoryMatch | None:
        query_embedding = self.embedder.embed(task)
        candidates: list[tuple[float, dict[str, Any]]] = []
        for item in self._iter_index_items():
            candidate_task = str(item.get("task", ""))
            if not candidate_task:
                continue
            candidate_embedding = item.get("embedding")
            if not isinstance(candidate_embedding, list):
                candidate_embedding = self.embedder.embed(candidate_task)
            embedding_score = cosine_similarity(query_embedding, [float(value) for value in candidate_embedding])
            if embedding_score >= embedding_threshold:
                candidates.append((embedding_score, item))

        candidates = sorted(candidates, key=lambda candidate: candidate[0], reverse=True)[: max(1, max_candidates)]
        best: MemoryMatch | None = None
        for embedding_score, item in candidates:
            candidate_task = str(item.get("task", ""))
            path = Path(str(item.get("path", "")))
            if not path.is_absolute():
                path = self.root / path
            if not path.exists():
                continue
            memory = json.loads(path.read_text(encoding="utf-8"))
            rerank_score = self.reranker.score(task, candidate_task, embedding_score=embedding_score)
            if rerank_score < rerank_threshold:
                continue
            match = MemoryMatch(
                memory=memory,
                path=path,
                match_mode=MemoryMatchMode.FUZZY.value,
                score=embedding_score,
                rerank_score=rerank_score,
                matched_task=str(memory.get("task", candidate_task)),
                reason="embedding candidate passed lexical reranker",
            )
            if best is None or match.rerank_score > best.rerank_score:
                best = match
        return best

    def _iter_index_items(self) -> list[dict[str, Any]]:
        if self.index_path.exists():
            index = json.loads(self.index_path.read_text(encoding="utf-8"))
            items = index.get("items", [])
            if isinstance(items, list):
                return [item for item in items if isinstance(item, dict)]

        items = []
        for path in self.root.glob("*.json"):
            if path.name == self.index_path.name:
                continue
            try:
                memory = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            task = str(memory.get("task", ""))
            if task:
                items.append(
                    {
                        "task": task,
                        "normalized_task": normalize_task(task),
                        "task_key": task_key(task),
                        "path": str(path),
                        "keywords": memory.get("keywords", task_tokens(task)),
                        "embedding": memory.get("embedding", self.embedder.embed(task)),
                        "action_count": len(memory.get("actions", [])),
                        "updated_at": memory.get("updated_at", memory.get("created_at", "")),
                    }
                )
        return items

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
    def __init__(
        self,
        device,
        action_delay: float = 0.2,
        *,
        replay_level: str = ReplayLevel.ALL.value,
        grounder: ActionGrounder | None = None,
        grounding_dir: str | Path | None = None,
    ):
        self.device = device
        self.action_delay = action_delay
        self.replay_level = ReplayLevel.parse(replay_level)
        self.grounder = grounder
        self.grounding_dir = Path(grounding_dir) if grounding_dir else None
        self.grounded_actions = 0
        self.skipped_actions = 0

    def replay(self, memory: Mapping[str, Any], memory_path: str | Path | None = None) -> ReplayResult:
        started = time.monotonic()
        actions = list(memory.get("actions", []))
        action_index = 0
        try:
            for action_index, action in enumerate(actions, start=1):
                self.perform(action)
                time.sleep(self.action_delay)
        except Exception as exc:
            return ReplayResult(
                status="error",
                action_count=action_index,
                memory_path=Path(memory_path) if memory_path else None,
                error=str(exc),
                elapsed_seconds=time.monotonic() - started,
                replay_level=self.replay_level.value,
                grounded_actions=self.grounded_actions,
                skipped_actions=self.skipped_actions,
            )

        return ReplayResult(
            status="success",
            action_count=len(actions),
            memory_path=Path(memory_path) if memory_path else None,
            elapsed_seconds=time.monotonic() - started,
            replay_level=self.replay_level.value,
            grounded_actions=self.grounded_actions,
            skipped_actions=self.skipped_actions,
        )

    def perform(self, action: Mapping[str, Any]) -> None:
        action_type = str(action.get("type", "")).lower()

        if action_type in {"click", "tap"}:
            point = self._point_for_pointer_action(action)
            if point is None:
                return
            x, y = point
            self.device.click(x, y)
        elif action_type in {"long_press", "long_click", "longclick"}:
            point = self._point_for_pointer_action(action)
            if point is None:
                return
            x, y = point
            self.device.long_click(x, y)
        elif action_type in {"double_tap", "double_click", "doubleclick"}:
            point = self._point_for_pointer_action(action)
            if point is None:
                return
            x, y = point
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

    def _point_for_pointer_action(self, action: Mapping[str, Any]) -> tuple[Any, Any] | None:
        if self.replay_level is ReplayLevel.REASONING and self.grounder is not None:
            try:
                decision = self._ground_action(action)
            except Exception:
                decision = None
            point = self._resolve_grounding_decision(decision)
            if point is not None or isinstance(decision, GroundingDecision):
                return point
        return self._point(action)

    def _ground_action(self, action: Mapping[str, Any]) -> tuple[Any, Any] | GroundingDecision | None:
        screenshot_path = self._capture_grounding_screenshot()
        return self.grounder.ground(action, screenshot_path) if self.grounder else None

    def _resolve_grounding_decision(
        self, decision: tuple[Any, Any] | GroundingDecision | None
    ) -> tuple[Any, Any] | None:
        if isinstance(decision, GroundingDecision):
            if decision.skip:
                self.skipped_actions += 1
                return None
            if decision.coordinate is not None:
                self.grounded_actions += 1
                return decision.coordinate
            return None
        if decision is not None:
            self.grounded_actions += 1
            return decision
        return None

    def _capture_grounding_screenshot(self) -> Path | None:
        if self.grounding_dir is None or not hasattr(self.device, "screenshot"):
            return None
        self.grounding_dir.mkdir(parents=True, exist_ok=True)
        screenshot_path = self.grounding_dir / f"reground_{self.grounded_actions + 1:03d}.jpg"
        self.device.screenshot(screenshot_path)
        return screenshot_path

    @staticmethod
    def _point(action: Mapping[str, Any]) -> tuple[Any, Any]:
        if "coordinate" in action:
            return action["coordinate"][0], action["coordinate"][1]
        if "position_x" in action and "position_y" in action:
            return action["position_x"], action["position_y"]
        if "points" in action and len(action["points"]) >= 2:
            return action["points"][0], action["points"][1]
        raise ValueError("Replay click action is missing coordinates")
