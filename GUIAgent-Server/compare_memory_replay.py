#!/usr/bin/env python3
"""Compare model-run and trajectory-memory replay time for one GUI task."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Any

from run_task import poll_task, request_json, wait_for_agent, wait_for_server


DEFAULT_TASK = "Open browser and search openharmony.cn"


def server_is_running(base_url: str) -> bool:
    try:
        request_json("GET", f"{base_url}/health", timeout=2)
        return True
    except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError):
        return False


def start_server(
    host: str,
    port: int,
    memory_mode: str,
    log_path: Path,
    *,
    memory_match_mode: str,
    memory_replay_level: str,
) -> subprocess.Popen[str]:
    repo_root = Path(__file__).resolve().parents[1]
    script = repo_root / "GUIAgent-Server" / "run_server.py"
    env = os.environ.copy()
    env["GUIAGENT_MEMORY_MODE"] = memory_mode
    env["GUIAGENT_MEMORY_MATCH_MODE"] = memory_match_mode
    env["GUIAGENT_MEMORY_REPLAY_LEVEL"] = memory_replay_level
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, str(script), "--host", host, "--port", str(port)],
        cwd=str(repo_root),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
    )
    process._guiagent_log_file = log_file  # type: ignore[attr-defined]
    return process


def stop_server(process: subprocess.Popen[str] | None) -> None:
    if process is None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    log_file = getattr(process, "_guiagent_log_file", None)
    if log_file is not None:
        log_file.close()


def wait_for_server_down(base_url: str, timeout_seconds: float = 10) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not server_is_running(base_url):
            return
        time.sleep(0.25)
    raise RuntimeError(f"Server did not stop at {base_url}")


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    parsed = json.loads(path.read_text(encoding="utf-8"))
    return parsed if isinstance(parsed, dict) else None


def extract_metrics(label: str, state: dict[str, Any], wall_seconds: float) -> dict[str, Any]:
    runner_result = state.get("runnerResult")
    if not isinstance(runner_result, dict):
        return {"label": label, "status": "unknown", "wall_seconds": wall_seconds}

    result = runner_result.get("result")
    result = result if isinstance(result, dict) else {}
    run_dir_text = runner_result.get("runDir")
    run_dir = Path(run_dir_text) if isinstance(run_dir_text, str) else None
    actions = load_json(run_dir / "actions.json") if run_dir else None
    replay = load_json(run_dir / "memory_replay_result.json") if run_dir else None

    metrics: dict[str, Any] = {
        "label": label,
        "status": runner_result.get("status"),
        "source": runner_result.get("source"),
        "memory_mode": runner_result.get("memoryMode"),
        "memory_match_mode": runner_result.get("memoryMatchMode"),
        "memory_replay_level": runner_result.get("memoryReplayLevel"),
        "memory_path": runner_result.get("memoryPath"),
        "run_dir": run_dir_text,
        "wall_seconds": round(wall_seconds, 3),
        "runner_status": state.get("runnerStatus"),
        "step_count": result.get("step_count"),
        "action_count": result.get("action_count"),
        "message": result.get("message"),
    }
    if actions:
        metrics["actions_total_seconds"] = actions.get("total_time")
        metrics["actions_count"] = actions.get("action_count")
        metrics["actions_status"] = actions.get("status")
    if replay:
        metrics["replay_elapsed_seconds"] = replay.get("elapsed_seconds")
        metrics["replay_action_count"] = replay.get("action_count")
        metrics["replay_grounded_actions"] = replay.get("grounded_actions")
        match = replay.get("match")
        if isinstance(match, dict):
            metrics["matched_task"] = match.get("matched_task")
            metrics["match_mode"] = match.get("match_mode")
            metrics["match_score"] = match.get("score")
            metrics["rerank_score"] = match.get("rerank_score")
    elif result.get("elapsed_seconds") is not None:
        metrics["replay_elapsed_seconds"] = result.get("elapsed_seconds")
    return metrics


def run_once(
    *,
    label: str,
    memory_mode: str,
    task: str,
    host: str,
    port: int,
    server_url: str,
    output_dir: Path,
    server_timeout: float,
    agent_timeout: float,
    task_timeout: float,
    poll_seconds: float,
    start_oh_agent: bool,
    oh_bundle: str,
    oh_ability: str,
    memory_match_mode: str,
    memory_replay_level: str,
) -> dict[str, Any]:
    print(
        f"\n== {label}: memory_mode={memory_mode} match={memory_match_mode} replay_level={memory_replay_level} ==",
        flush=True,
    )
    process: subprocess.Popen[str] | None = None
    try:
        process = start_server(
            host,
            port,
            memory_mode,
            output_dir / f"server_{label}.log",
            memory_match_mode=memory_match_mode,
            memory_replay_level=memory_replay_level,
        )
        health = wait_for_server(server_url, server_timeout)
        print(
            "server ok "
            f"model={health.get('model')} agentConnected={health.get('agentConnected')} "
            f"memory={health.get('memoryMode')}:{health.get('memoryMatchMode')}:{health.get('memoryReplayLevel')}",
            flush=True,
        )
        if start_oh_agent and health.get("agentConnected") is not True:
            subprocess.run(
                ["hdc", "shell", "aa", "start", "-b", oh_bundle, "-a", oh_ability],
                cwd=str(Path(__file__).resolve().parents[1]),
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        health = wait_for_agent(server_url, agent_timeout)
        print(
            "agent connected "
            f"model={health.get('model')} memory={health.get('memoryMode')}:{health.get('memoryMatchMode')}:{health.get('memoryReplayLevel')}",
            flush=True,
        )

        started_at = time.monotonic()
        response = request_json("POST", f"{server_url}/task", {"task": task}, timeout=10)
        print(f"task submitted: {response.get('task')}", flush=True)
        final_state = poll_task(server_url, task_timeout, poll_seconds)
        wall_seconds = time.monotonic() - started_at
        metrics = extract_metrics(label, final_state, wall_seconds)
        print(
            f"{label} done source={metrics.get('source')} status={metrics.get('status')} "
            f"wall={metrics.get('wall_seconds')}s runDir={metrics.get('run_dir')}",
            flush=True,
        )
        return metrics
    finally:
        stop_server(process)
        wait_for_server_down(server_url)


def print_summary(results: list[dict[str, Any]]) -> None:
    print("\nSummary")
    print("label,source,memory_mode,match_mode,replay_level,status,wall_seconds,inner_seconds,matched_task,run_dir")
    for item in results:
        inner_seconds = item.get("actions_total_seconds", item.get("replay_elapsed_seconds", ""))
        print(
            f"{item.get('label')},{item.get('source')},{item.get('memory_mode')},"
            f"{item.get('match_mode', item.get('memory_match_mode'))},{item.get('memory_replay_level')},"
            f"{item.get('status')},{item.get('wall_seconds')},{inner_seconds},"
            f"{item.get('matched_task', '')},{item.get('run_dir')}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run one task through model planning and then trajectory-memory replay, recording both timings."
    )
    parser.add_argument("task", nargs="?", default=DEFAULT_TASK)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--server-url", default=None)
    parser.add_argument("--server-timeout", type=float, default=20)
    parser.add_argument("--agent-timeout", type=float, default=90)
    parser.add_argument("--task-timeout", type=float, default=300)
    parser.add_argument("--poll", type=float, default=1)
    parser.add_argument(
        "--start-oh-agent",
        action="store_true",
        help="Start the GUIAgent-OH app through hdc after each server start.",
    )
    parser.add_argument("--oh-bundle", default="com.example.guiagent")
    parser.add_argument("--oh-ability", default="EntryAbility")
    parser.add_argument("--memory-match-mode", choices=("exact", "fuzzy"), default="exact")
    parser.add_argument("--memory-replay-level", choices=("all", "reasoning"), default="all")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory for comparison JSON and per-run server logs.",
    )
    args = parser.parse_args()

    server_url = args.server_url or f"http://127.0.0.1:{args.port}"
    if server_is_running(server_url):
        raise RuntimeError(
            f"{server_url} already has a running server. Stop it before running this comparison "
            "so the script can restart the server with record/replay modes."
        )

    repo_root = Path(__file__).resolve().parents[1]
    output_dir = Path(args.output_dir) if args.output_dir else (
        repo_root
        / "data"
        / "traces"
        / "memory_compare"
        / datetime.now().strftime("%Y%m%d_%H%M%S")
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    results.append(
        run_once(
            label="model_run",
            memory_mode="record",
            task=args.task,
            host=args.host,
            port=args.port,
            server_url=server_url,
            output_dir=output_dir,
            server_timeout=args.server_timeout,
            agent_timeout=args.agent_timeout,
            task_timeout=args.task_timeout,
            poll_seconds=args.poll,
            start_oh_agent=args.start_oh_agent,
            oh_bundle=args.oh_bundle,
            oh_ability=args.oh_ability,
            memory_match_mode=args.memory_match_mode,
            memory_replay_level=args.memory_replay_level,
        )
    )
    time.sleep(1)
    results.append(
        run_once(
            label="memory_replay",
            memory_mode="replay",
            task=args.task,
            host=args.host,
            port=args.port,
            server_url=server_url,
            output_dir=output_dir,
            server_timeout=args.server_timeout,
            agent_timeout=args.agent_timeout,
            task_timeout=args.task_timeout,
            poll_seconds=args.poll,
            start_oh_agent=args.start_oh_agent,
            oh_bundle=args.oh_bundle,
            oh_ability=args.oh_ability,
            memory_match_mode=args.memory_match_mode,
            memory_replay_level=args.memory_replay_level,
        )
    )

    report = {
        "task": args.task,
        "server_url": server_url,
        "memory_match_mode": args.memory_match_mode,
        "memory_replay_level": args.memory_replay_level,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "results": results,
    }
    report_path = output_dir / "comparison.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print_summary(results)
    print(f"\nreport: {report_path}", flush=True)
    return 0 if all(item.get("status") == "success" for item in results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
