#!/usr/bin/env python3
"""Submit a natural-language task to the GUIAgent OpenHarmony server."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


TERMINAL_STATUSES = {"finished", "success", "failed", "error", "unknown"}


def request_json(method: str, url: str, payload: dict[str, Any] | None = None, timeout: float = 5) -> dict[str, Any]:
    data = None
    headers = {"accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["content-type"] = "application/json"

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        raise RuntimeError(f"Expected JSON object from {url}, got {type(parsed).__name__}")
    return parsed


def wait_for_server(base_url: str, timeout_seconds: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return request_json("GET", f"{base_url}/health", timeout=3)
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(0.5)
    raise RuntimeError(f"Server did not become ready at {base_url}: {last_error}")


def wait_for_agent(base_url: str, timeout_seconds: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_health: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last_health = request_json("GET", f"{base_url}/health", timeout=3)
        if last_health.get("agentConnected") is True:
            return last_health
        time.sleep(1)
    raise RuntimeError(f"OpenHarmony local agent is not connected. Last health: {last_health}")


def summarize_state(state: dict[str, Any]) -> str:
    status = str(state.get("runnerStatus", "unknown"))
    last_command = state.get("lastCommand")
    last_result = state.get("lastResult")
    runner_result = state.get("runnerResult")
    command_text = "-"
    result_text = "-"
    source_text = "-"

    if isinstance(last_command, dict):
        command_text = str(last_command.get("action", "-"))
    if isinstance(last_result, dict):
        payload = last_result.get("payload")
        if isinstance(payload, dict):
            result_text = f"{payload.get('action', '-')}: {payload.get('message', '-')}"
    if isinstance(runner_result, dict):
        source = runner_result.get("source")
        memory_mode = runner_result.get("memoryMode")
        match_mode = runner_result.get("memoryMatchMode")
        replay_level = runner_result.get("memoryReplayLevel")
        if source or memory_mode:
            source_text = f"{source or '-'}:{memory_mode or '-'}"
            if match_mode or replay_level:
                source_text += f":{match_mode or '-'}:{replay_level or '-'}"
        result = runner_result.get("result")
        if isinstance(result, dict) and isinstance(result.get("match"), dict):
            match = result["match"]
            source_text += f" matched={match.get('matched_task', '-')}"
    return f"runner={status} source={source_text} lastCommand={command_text} lastResult={result_text}"


def poll_task(base_url: str, timeout_seconds: float, poll_seconds: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last_line = ""
    while time.monotonic() < deadline:
        state = request_json("GET", f"{base_url}/state", timeout=5)
        line = summarize_state(state)
        if line != last_line:
            print(line, flush=True)
            last_line = line

        runner_status = str(state.get("runnerStatus", "unknown"))
        runner_result = state.get("runnerResult")
        if runner_result is not None or runner_status in TERMINAL_STATUSES:
            return state
        time.sleep(poll_seconds)
    raise RuntimeError(f"Task timed out after {timeout_seconds:.0f}s")


def start_server(host: str, port: int) -> subprocess.Popen[str]:
    repo_root = Path(__file__).resolve().parents[1]
    script = repo_root / "GUIAgent-Server" / "run_server.py"
    command = [sys.executable, str(script), "--host", host, "--port", str(port)]
    return subprocess.Popen(command, cwd=str(repo_root), text=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run a natural-language GUI task through the GUIAgent server and OH local agent."
    )
    parser.add_argument("task", help="Natural-language task, e.g. 'Open browser and search openharmony.cn'.")
    parser.add_argument("--server-url", default="http://127.0.0.1:8766", help="Base HTTP URL for GUIAgent server.")
    parser.add_argument("--start-server", action="store_true", help="Start GUIAgent-Server/run_server.py first.")
    parser.add_argument("--host", default="0.0.0.0", help="Server host used with --start-server.")
    parser.add_argument("--port", type=int, default=8766, help="Server port used with --start-server.")
    parser.add_argument("--server-timeout", type=float, default=20, help="Seconds to wait for server readiness.")
    parser.add_argument("--agent-timeout", type=float, default=60, help="Seconds to wait for OH local agent connection.")
    parser.add_argument("--task-timeout", type=float, default=300, help="Seconds to wait for task completion.")
    parser.add_argument("--poll", type=float, default=2, help="Polling interval in seconds.")
    parser.add_argument("--json", action="store_true", help="Print final /state response as formatted JSON.")
    args = parser.parse_args()

    server_process: subprocess.Popen[str] | None = None
    try:
        if args.start_server:
            server_process = start_server(args.host, args.port)

        health = wait_for_server(args.server_url, args.server_timeout)
        print(
            "server ok "
            f"model={health.get('model')} agentConnected={health.get('agentConnected')} "
            f"memory={health.get('memoryMode')}:{health.get('memoryMatchMode')}:{health.get('memoryReplayLevel')}",
            flush=True,
        )

        health = wait_for_agent(args.server_url, args.agent_timeout)
        print(
            "agent connected "
            f"model={health.get('model')} memory={health.get('memoryMode')}:{health.get('memoryMatchMode')}:{health.get('memoryReplayLevel')}",
            flush=True,
        )

        response = request_json("POST", f"{args.server_url}/task", {"task": args.task}, timeout=10)
        print(f"task submitted: {response.get('task')}", flush=True)

        final_state = poll_task(args.server_url, args.task_timeout, args.poll)
        if args.json:
            print(json.dumps(final_state, ensure_ascii=False, indent=2), flush=True)

        status = str(final_state.get("runnerStatus", "unknown"))
        if status == "error":
            return 2
        return 0
    finally:
        if server_process is not None:
            server_process.terminate()
            try:
                server_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
