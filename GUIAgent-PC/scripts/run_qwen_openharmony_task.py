#!/usr/bin/env python3
"""Run a MobiAgent Qwen task with the external OpenHarmony HDC adapter."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MOBIAGENT_RUNNER = ROOT / "third-party" / "MobiAgent" / "runner"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(MOBIAGENT_RUNNER))

from guiagent.adapters import MobiAgentDeviceAdapter
from guiagent.memory import TrajectoryMemoryStore, TrajectoryReplayer
from task_manager import TaskManager


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        stream=sys.stdout,
        force=True,
    )


def safe_task_name(task: str) -> str:
    return "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in task)[:50].strip() or "task"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Qwen VLM + OpenHarmony HDC task without modifying MobiAgent.")
    parser.add_argument("--task", required=True, help="Task description to execute.")
    parser.add_argument("--api-key", default=None, help="DashScope API key. Defaults to DASHSCOPE_API_KEY.")
    parser.add_argument(
        "--api-base",
        default=None,
        help="OpenAI-compatible base URL. Defaults to DASHSCOPE_BASE_URL or DashScope compatible endpoint.",
    )
    parser.add_argument("--model", default=None, help="Qwen model name. Defaults to QWEN_MODEL or qwen3.6-flash.")
    parser.add_argument("--device-id", default=None, help="HDC target id. Defaults to HDC_DEVICE_ID.")
    parser.add_argument("--hdc-path", default=None, help="Path to hdc. Defaults to HDC_PATH or hdc.")
    parser.add_argument(
        "--connection-mode",
        choices=["usb", "tcp"],
        default=os.environ.get("HDC_CONNECTION_MODE", "usb"),
        help="Use USB HDC or connect through HDC TCP.",
    )
    parser.add_argument("--tcp-host", default=os.environ.get("HDC_TCP_HOST"), help="OpenHarmony device IP for TCP HDC.")
    parser.add_argument("--tcp-port", type=int, default=int(os.environ.get("HDC_TCP_PORT", "8710")), help="OpenHarmony HDC TCP port.")
    parser.add_argument(
        "--tcp-enable-from-usb",
        action="store_true",
        default=os.environ.get("HDC_TCP_ENABLE_FROM_USB", "").lower() in {"1", "true", "yes", "on"},
        help="Before TCP connect, use the current USB target to run `hdc tmode port`.",
    )
    parser.add_argument("--start-app", default=None, help="Optionally start an app through HDC before the agent loop.")
    parser.add_argument("--output-dir", default=None, help="Output directory. Defaults to GUIAGENT_TRACE_DIR/qwen_runs.")
    parser.add_argument("--max-steps", type=int, default=None, help="Maximum task steps. Defaults to GUIAGENT_MAX_STEPS or 20.")
    parser.add_argument("--temperature", type=float, default=0.0, help="Model temperature.")
    parser.add_argument("--draw", action="store_true", help="Draw action visualizations when supported by MobiAgent.")
    parser.add_argument(
        "--memory-mode",
        default=os.environ.get("GUIAGENT_MEMORY_MODE", "replay-or-run"),
        choices=["off", "record", "replay", "replay-or-run"],
        help="Trajectory memory mode. replay-or-run replays cached actions first, then falls back to MobiAgent.",
    )
    parser.add_argument(
        "--memory-dir",
        default=os.environ.get("GUIAGENT_MEMORY_DIR", "data/memory/openharmony"),
        help="Directory for task trajectory memory.",
    )
    parser.add_argument(
        "--memory-match-mode",
        default=os.environ.get("GUIAGENT_MEMORY_MATCH_MODE", "exact"),
        choices=["exact", "fuzzy"],
        help="Trajectory memory retrieval mode.",
    )
    parser.add_argument(
        "--memory-replay-level",
        default=os.environ.get("GUIAGENT_MEMORY_REPLAY_LEVEL", "all"),
        choices=["all", "reasoning"],
        help="Replay all cached primitives or replay pointer reasoning with optional re-grounding.",
    )
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args()


def configure_qwen_for_unmarked_screens() -> None:
    """Make MobiAgent's Qwen provider work when SoM layers are unavailable."""
    import providers.qwen.qwen_task as qwen_task

    coordinate_note = """

## 无标注层兼容要求
如果当前标注层级为 0，说明没有可用的 UI 元素索引。此时不要输出 `params.index`。
禁止在标注层级为 0 时输出 CLICK index 或 INPUT index；这类动作会执行失败。
需要点击时请直接输出坐标：
{
  "reasoning": "...",
  "action": "CLICK",
  "params": {"coordinate": [x, y]}
}
坐标范围仍为 0-1000，例如屏幕中心是 [500, 500]。
如果任务需要打开应用，优先使用 OPEN_APP 动作，不要在桌面反复寻找图标。常用 app_name：
- 设置/settings
- 浏览器/browser
- 备忘录/notes
- 信息/messages
如果看到浏览器图标或任务要求打开浏览器，也优先输出：
{"reasoning": "...", "action": "OPEN_APP", "params": {"app_name": "browser"}}
INPUT 动作不需要 index。只要输入框已经聚焦、键盘已弹出或刚点击过搜索框/地址栏，就直接输出：
{"reasoning": "...", "action": "INPUT", "params": {"text": "openharmony.cn"}}
当前输入法只支持英文/ASCII 输入，并且不要输入空格。凡是需要输入中文查询词、网址或文本时，必须改写成无空格英文 ASCII。
例如：“OpenHarmony官网”应输入 “openharmony.cn”，不要输入中文，也不要输入带空格的英文短语。
"""
    if "无标注层兼容要求" not in qwen_task.SYSTEM_PROMPT:
        qwen_task.SYSTEM_PROMPT = qwen_task.SYSTEM_PROMPT + coordinate_note


def main() -> int:
    load_env(ROOT / ".env")
    load_env(ROOT.parent / ".env")
    args = parse_args()
    setup_logging(args.log_level)

    api_base = args.api_base or os.environ.get("DASHSCOPE_BASE_URL") or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    model = args.model or os.environ.get("QWEN_MODEL") or "qwen3.6-flash"
    max_steps = args.max_steps or int(os.environ.get("GUIAGENT_MAX_STEPS", "20"))
    base_output_dir = Path(args.output_dir or os.environ.get("GUIAGENT_TRACE_DIR", "data/traces")) / "qwen_openharmony"
    run_dir = base_output_dir / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{safe_task_name(args.task)}"
    run_dir.mkdir(parents=True, exist_ok=True)

    device = MobiAgentDeviceAdapter(
        device_id=args.device_id or os.environ.get("HDC_DEVICE_ID") or None,
        hdc_path=args.hdc_path or os.environ.get("HDC_PATH", "hdc"),
        connection_mode=args.connection_mode,
        tcp_host=args.tcp_host,
        tcp_port=args.tcp_port,
        tcp_enable_from_usb=args.tcp_enable_from_usb,
        action_delay=0.5,
    )
    if args.start_app:
        logging.info("Pre-starting app through HDC: %s", args.start_app)
        device.start_app(args.start_app)

    memory_store = TrajectoryMemoryStore(args.memory_dir)
    if args.memory_mode in {"replay", "replay-or-run"}:
        match = memory_store.find(args.task, match_mode=args.memory_match_mode)
        if match:
            logging.info("Replaying cached trajectory: %s", match.path)
            logging.info("Memory match: mode=%s matched_task=%s score=%.3f rerank=%.3f", match.match_mode, match.matched_task, match.score, match.rerank_score)
            replay_result = TrajectoryReplayer(device, replay_level=args.memory_replay_level).replay(match.memory, match.path)
            replay_path = run_dir / "memory_replay_result.json"
            replay_payload = replay_result.to_dict()
            replay_payload["match"] = match.to_dict()
            replay_path.write_text(json.dumps(replay_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            logging.info("Memory replay result saved: %s", replay_path)
            logging.info("Memory replay status: %s", replay_result.status)
            if replay_result.status == "success" or args.memory_mode == "replay":
                return 0 if replay_result.status == "success" else 1
            logging.warning("Memory replay failed, falling back to MobiAgent: %s", replay_result.error)
        elif args.memory_mode == "replay":
            logging.error("No trajectory memory found for task: %s", args.task)
            return 1

    api_key = args.api_key or os.environ.get("DASHSCOPE_API_KEY")
    if not api_key:
        raise SystemExit("DASHSCOPE_API_KEY is required. Set it in .env or pass --api-key.")

    logging.info("Using Qwen model: %s", model)
    logging.info("Using API base: %s", api_base)
    logging.info("Output directory: %s", run_dir)

    configure_qwen_for_unmarked_screens()
    task_manager = TaskManager(
        provider="qwen",
        task_description=args.task,
        device=device,
        data_dir=str(run_dir),
        device_type="Harmony",
        max_steps=max_steps,
        draw=args.draw,
        api_base=api_base,
        api_key=api_key,
        model=model,
        temperature=args.temperature,
        model_name=model,
    )
    result = task_manager.execute()

    result_path = run_dir / "external_runner_result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.memory_mode in {"record", "replay-or-run"}:
        actions_path = run_dir / "actions.json"
        if actions_path.exists():
            memory_path = memory_store.save_from_actions_file(args.task, actions_path, source_run_dir=run_dir)
            if memory_path:
                logging.info("Trajectory memory updated: %s", memory_path)
            else:
                logging.info("Trajectory memory not updated: no successful replayable actions.")
    logging.info("Result saved: %s", result_path)
    logging.info("Status: %s", result.get("status", "unknown"))
    return 0 if result.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
