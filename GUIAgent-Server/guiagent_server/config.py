"""Runtime configuration for the GUIAgent server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@dataclass(frozen=True)
class Settings:
    dashscope_api_key: str = os.environ.get("DASHSCOPE_API_KEY", "")
    dashscope_base_url: str = os.environ.get("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    qwen_model: str = os.environ.get("QWEN_MODEL", "qwen3.6-flash")
    default_task: str = os.environ.get("GUIAGENT_SERVER_TASK", "Observe the current screen and choose the next useful action.")
    max_screenshot_bytes: int = int(os.environ.get("GUIAGENT_MAX_SCREENSHOT_BYTES", str(8 * 1024 * 1024)))
    max_steps: int = int(os.environ.get("GUIAGENT_MAX_STEPS", "20"))
    trace_dir: Path = Path(os.environ.get("GUIAGENT_TRACE_DIR", str(ROOT / "GUIAgent-PC" / "data" / "traces")))
    memory_mode: str = os.environ.get("GUIAGENT_MEMORY_MODE", "replay-or-run")
    memory_dir: Path = Path(os.environ.get("GUIAGENT_MEMORY_DIR", str(ROOT / "GUIAgent-PC" / "data" / "memory" / "openharmony_local_agent")))
    memory_replay_delay: float = float(os.environ.get("GUIAGENT_MEMORY_REPLAY_DELAY", "0.2"))
    memory_match_mode: str = os.environ.get("GUIAGENT_MEMORY_MATCH_MODE", "exact")
    memory_replay_level: str = os.environ.get("GUIAGENT_MEMORY_REPLAY_LEVEL", "all")
    memory_embedding_threshold: float = float(os.environ.get("GUIAGENT_MEMORY_EMBEDDING_THRESHOLD", "0.45"))
    memory_rerank_threshold: float = float(os.environ.get("GUIAGENT_MEMORY_RERANK_THRESHOLD", "0.50"))
    memory_max_candidates: int = int(os.environ.get("GUIAGENT_MEMORY_MAX_CANDIDATES", "5"))


settings = Settings()
