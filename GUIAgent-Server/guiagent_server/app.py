"""FastAPI app for the OpenHarmony local-agent server."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
import sys
import threading
import time
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .config import settings
from .protocol import AgentAction, AgentCommand, Screenshot
from .tracing import TraceRecorder, summarize_payload


REPO_ROOT = Path(__file__).resolve().parents[2]
GUIAGENT_PC_ROOT = REPO_ROOT / "GUIAgent-PC"
MOBIAGENT_RUNNER = REPO_ROOT / "third-party" / "MobiAgent" / "runner"
for path in (GUIAGENT_PC_ROOT, MOBIAGENT_RUNNER):
    path_text = str(path)
    if path_text not in sys.path:
        sys.path.insert(0, path_text)

from guiagent.adapters import MobiAgentDeviceAdapter
from guiagent.controllers import LocalAgentConnectionError, OpenHarmonyLocalAgentController
from guiagent.memory import TrajectoryMemoryStore, TrajectoryReplayer, validate_actions_for_task


app = FastAPI(title="GUIAgent OpenHarmony Server")


class ServerState:
    def __init__(self) -> None:
        self.task: str = settings.default_task
        self.history: list[dict[str, Any]] = []
        self.last_command: AgentCommand | None = None
        self.last_result: dict[str, Any] | None = None
        self.agent_connected: bool = False
        self.active_websocket: WebSocket | None = None
        self.controller: OpenHarmonyLocalAgentController = OpenHarmonyLocalAgentController()
        self.runner_task: asyncio.Task[dict[str, Any]] | None = None
        self.runner_status: str = "idle"
        self.runner_result: dict[str, Any] | None = None
        self.trace_recorder: TraceRecorder = TraceRecorder(settings.trace_dir / "server_trace")
        self.command_started_at: dict[str, float] = {}
        self._history_lock = threading.Lock()
        self.record("trace_opened", {"path": str(self.trace_recorder.path)})

    def record(self, event: str, payload: dict[str, Any]) -> None:
        summary = summarize_payload(payload)
        with self._history_lock:
            self.history.append(
                {
                    "time": datetime.now().isoformat(timespec="seconds"),
                    "event": event,
                    "payload": summary,
                }
            )
            self.history = self.history[-50:]
        try:
            self.trace_recorder.record(event, payload)
        except OSError as exc:
            with self._history_lock:
                self.history.append(
                    {
                        "time": datetime.now().isoformat(timespec="seconds"),
                        "event": "trace_error",
                        "payload": {"error": repr(exc)},
                    }
                )

    def mark_command_sent(self, command_id: str, action: str, params: dict[str, Any]) -> dict[str, Any]:
        self.command_started_at[command_id] = time.monotonic()
        return {
            "id": command_id,
            "action": action,
            "params": params,
            "pendingCommands": len(self.command_started_at),
        }

    def mark_command_finished(self, command_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        started_at = self.command_started_at.pop(command_id, None)
        latency_ms = round((time.monotonic() - started_at) * 1000, 2) if started_at is not None else None
        return {
            "id": command_id,
            "ok": payload.get("ok"),
            "action": payload.get("action"),
            "message": payload.get("message"),
            "latencyMs": latency_ms,
            "pendingCommands": len(self.command_started_at),
        }


state = ServerState()


class TaskRequest(BaseModel):
    task: str


class CommandRequest(BaseModel):
    action: AgentAction
    params: dict[str, Any] = Field(default_factory=dict)


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "agentConnected": state.agent_connected,
        "model": settings.qwen_model,
        "task": state.task,
        "tracePath": str(state.trace_recorder.path),
    }


@app.post("/task")
async def set_task(request: TaskRequest) -> dict[str, Any]:
    state.task = request.task
    state.record("task", {"task": request.task})
    if not state.agent_connected:
        raise HTTPException(status_code=409, detail="OpenHarmony local agent is not connected")
    if state.runner_task and not state.runner_task.done():
        raise HTTPException(status_code=409, detail="A GUIAgent-PC runner task is already running")

    state.runner_status = "running"
    state.runner_result = None
    state.runner_task = asyncio.create_task(run_pc_runner(request.task))
    return {"ok": True, "task": state.task, "runnerStatus": state.runner_status}


@app.post("/command")
async def send_manual_command(request: CommandRequest) -> dict[str, Any]:
    if state.active_websocket is None:
        raise HTTPException(status_code=409, detail="OpenHarmony local agent is not connected")

    command = AgentCommand(action=request.action, params=request.params)
    await send_command(state.active_websocket, command)
    return {"ok": True, "command": command.to_wire()}


@app.get("/state")
async def get_state() -> dict[str, Any]:
    return {
        "task": state.task,
        "agentConnected": state.agent_connected,
        "runnerStatus": state.runner_status,
        "lastCommand": state.last_command.to_wire() if state.last_command else None,
        "lastResult": state.last_result,
        "runnerResult": state.runner_result,
        "tracePath": str(state.trace_recorder.path),
        "history": state.history[-20:],
    }


@app.websocket("/")
@app.websocket("/agent")
@app.websocket("/ws")
@app.websocket("/health")
async def agent_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    state.agent_connected = True
    state.active_websocket = websocket
    state.controller.attach(asyncio.get_running_loop(), send_wire_command)
    state.record("connect", {"client": str(websocket.client)})
    try:
        while True:
            raw = await websocket.receive_text()
            await handle_agent_message(websocket, raw)
    except WebSocketDisconnect:
        state.record("disconnect", {"client": str(websocket.client)})
    finally:
        state.agent_connected = False
        if state.active_websocket is websocket:
            state.active_websocket = None
            state.controller.detach()


async def handle_agent_message(websocket: WebSocket, raw: str) -> None:
    raw_bytes = len(raw.encode("utf-8", errors="replace"))
    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        state.record("bad_json", {"rawBytes": raw_bytes, "raw": raw[:300]})
        return

    msg_type = str(message.get("type", "unknown"))
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    state.record(
        "ws_receive",
        {
            "type": msg_type,
            "id": message.get("id"),
            "rawBytes": raw_bytes,
        },
    )

    if msg_type == "hello":
        state.record("hello", payload)
        return

    if msg_type == "heartbeat":
        state.record("heartbeat", {"timestamp": payload.get("timestamp")})
        return

    if msg_type == "status":
        state.record("agent_status", payload)
        return

    if msg_type == "result":
        state.last_result = summarize_payload(message)
        state.controller.handle_result(message)
        state.record("command_result", state.mark_command_finished(str(message.get("id", "")), payload))
        state.record("result", payload)
        return

    if msg_type == "error":
        state.last_result = summarize_payload(message)
        state.controller.handle_result(message)
        state.record("command_result", state.mark_command_finished(str(message.get("id", "")), payload))
        state.record("agent_error", payload)
        return

    if msg_type == "screenshot":
        screenshot = Screenshot.from_payload(payload)
        state.record(
            "screenshot",
            {
                "status": screenshot.status,
                "scope": screenshot.scope,
                "mime": screenshot.mime,
                "width": screenshot.width,
                "height": screenshot.height,
                "base64Bytes": len(screenshot.base64),
            },
        )
        return

    state.record("ignored", {"type": msg_type})


async def run_pc_runner(task: str) -> dict[str, Any]:
    state.record("runner_start", {"task": task, "memoryMode": settings.memory_mode})
    try:
        result = await asyncio.to_thread(execute_mobiagent_task, task)
        state.runner_result = summarize_payload(result)
        state.runner_status = str(result.get("status", "finished"))
        state.record("runner_result", state.runner_result)
        return result
    except Exception as exc:
        state.runner_status = "error"
        state.runner_result = {"error": repr(exc)}
        state.record("runner_error", state.runner_result)
        return state.runner_result


def execute_mobiagent_task(task: str) -> dict[str, Any]:
    run_dir = settings.trace_dir / "server_pc_runner" / datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    state.record("runner_run_dir", {"runDir": str(run_dir), "task": task})
    recover_initial_state(run_dir)
    device = MobiAgentDeviceAdapter(controller=state.controller)
    memory_store = TrajectoryMemoryStore(settings.memory_dir)

    replay_result = try_replay_memory(task, device, memory_store, run_dir)
    if replay_result:
        return replay_result

    if not settings.dashscope_api_key:
        raise RuntimeError("DASHSCOPE_API_KEY is required to run GUIAgent-PC MobiAgent/Qwen task")

    configure_qwen_for_unmarked_screens()
    from task_manager import TaskManager

    task_manager = TaskManager(
        provider="qwen",
        task_description=task,
        device=device,
        data_dir=str(run_dir),
        device_type="Harmony",
        max_steps=settings.max_steps,
        draw=False,
        api_base=settings.dashscope_base_url,
        api_key=settings.dashscope_api_key,
        model=settings.qwen_model,
        temperature=0.0,
        model_name=settings.qwen_model,
    )
    result = task_manager.execute()
    result_path = run_dir / "server_runner_result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    memory_path = update_memory_after_run(task, result, memory_store, run_dir)
    return {
        "status": result.get("status", "unknown"),
        "source": "model_run",
        "runDir": str(run_dir),
        "memoryMode": settings.memory_mode,
        "memoryPath": str(memory_path) if memory_path else None,
        "result": result,
    }


def recover_initial_state(run_dir: Path) -> None:
    state.record("initial_state_recovery_start", {"runDir": str(run_dir), "steps": ["unlock", "home"]})

    screenshot_path = run_dir / "initial_state_before_unlock.jpg"
    try:
        state.controller.screenshot(screenshot_path)
        state.record(
            "initial_state_recovery_screenshot",
            {
                "status": "ok",
                "path": str(screenshot_path),
                "screenSize": state.controller.screen_size,
            },
        )
    except Exception as exc:
        state.record(
            "initial_state_recovery_screenshot",
            {
                "status": "error",
                "path": str(screenshot_path),
                "error": repr(exc),
            },
        )

    errors: list[str] = []
    steps = [
        ("unlock", lambda: state.controller.swipe_with_coords(0.5, 0.86, 0.5, 0.18, 700)),
        ("home", state.controller.home),
    ]
    started_at = time.monotonic()
    for name, action in steps:
        step_started_at = time.monotonic()
        try:
            action()
            state.record(
                "initial_state_recovery_step",
                {
                    "step": name,
                    "status": "ok",
                    "latencyMs": round((time.monotonic() - step_started_at) * 1000, 2),
                },
            )
        except Exception as exc:
            error = f"{name}: {exc!r}"
            errors.append(error)
            state.record(
                "initial_state_recovery_step",
                {
                    "step": name,
                    "status": "error",
                    "error": error,
                    "latencyMs": round((time.monotonic() - step_started_at) * 1000, 2),
                },
            )

    result = {
        "status": "error" if errors else "success",
        "elapsedSeconds": round(time.monotonic() - started_at, 3),
    }
    if errors:
        result["errors"] = errors
        state.record("initial_state_recovery_result", result)
        raise RuntimeError("Initial state recovery failed: " + "; ".join(errors))

    state.record("initial_state_recovery_result", result)


def try_replay_memory(
    task: str,
    device: MobiAgentDeviceAdapter,
    memory_store: TrajectoryMemoryStore,
    run_dir: Path,
) -> dict[str, Any] | None:
    mode = settings.memory_mode.lower()
    if mode not in {"replay", "replay-or-run"}:
        return None

    memory = memory_store.load(task)
    if not memory:
        if mode == "replay":
            return {
                "status": "error",
                "source": "memory_replay",
                "runDir": str(run_dir),
                "memoryMode": mode,
                "result": {"error": f"No trajectory memory found for task: {task}"},
            }
        return None

    memory_path = memory_store.memory_path(task)
    validation_error = validate_actions_for_task(task, list(memory.get("actions", [])))
    if validation_error:
        result = {
            "status": "error",
            "action_count": len(memory.get("actions", [])),
            "error": f"invalid cached trajectory: {validation_error}",
            "memory_path": str(memory_path),
        }
        replay_path = run_dir / "memory_replay_result.json"
        replay_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        memory_store.record_replay_result(task, success=False, error=result["error"])
        state.record(
            "memory_replay_skipped",
            {
                "task": task,
                "memoryPath": str(memory_path),
                "reason": validation_error,
                "memoryMode": mode,
            },
        )
        if mode == "replay":
            return {
                "status": "error",
                "source": "memory_replay",
                "runDir": str(run_dir),
                "memoryMode": mode,
                "memoryPath": str(memory_path),
                "result": result,
            }
        return None

    replay_result = TrajectoryReplayer(device, action_delay=settings.memory_replay_delay).replay(memory, memory_path)
    memory_store.record_replay_result(
        task,
        success=replay_result.status == "success",
        error=replay_result.error,
    )
    replay_path = run_dir / "memory_replay_result.json"
    replay_path.write_text(json.dumps(replay_result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    if replay_result.status == "success" or mode == "replay":
        return {
            "status": replay_result.status,
            "source": "memory_replay",
            "runDir": str(run_dir),
            "memoryMode": mode,
            "memoryPath": str(memory_path),
            "result": replay_result.to_dict(),
        }

    state.record("memory_replay_failed", replay_result.to_dict())
    return None


def update_memory_after_run(
    task: str,
    result: dict[str, Any],
    memory_store: TrajectoryMemoryStore,
    run_dir: Path,
) -> Path | None:
    mode = settings.memory_mode.lower()
    if mode not in {"record", "replay-or-run"}:
        return None

    actions_path = run_dir / "actions.json"
    if not actions_path.exists():
        state.record("memory_record_skipped", {"reason": "actions.json not found", "runDir": str(run_dir)})
        return None

    memory_path = memory_store.save_from_actions_file(task, actions_path, source_run_dir=run_dir)
    if memory_path:
        state.record("memory_recorded", {"path": str(memory_path), "task": task})
    else:
        state.record(
            "memory_record_skipped",
            {"reason": "no successful replayable actions", "status": result.get("status"), "runDir": str(run_dir)},
        )
    return memory_path


def configure_qwen_for_unmarked_screens() -> None:
    import base_task
    import providers.qwen.qwen_task as qwen_task

    coordinate_note = """

## OpenHarmony local-agent execution requirements
The current OpenHarmony backend is controlled through a device-side local agent.
The current OpenHarmony screenshots often have no usable UI-element bounds.
If the prompt says there are 0 visual annotation layers, or the target element
has no visible numeric label, never output CLICK or LONG_PRESS with params.index.
Use params.coordinate: [x, y] instead, where coordinates remain in the
MobiAgent 0-1000 relative coordinate system; the runner converts them to
absolute screenshot pixels before calling the local-agent controller.
If the task names an application, prefer OPEN_APP with params.app_name over
searching launcher icons by swiping through the home screen.
OPEN_APP is supported for common app names such as settings and browser.
The current input method only supports English/ASCII text without spaces.
For settings, WLAN, Wi-Fi, or wifi tasks, use OPEN_APP with app_name settings
as the first action. Do not swipe the launcher to search for the Settings icon.
If Settings is open, there is no annotation layer, and the task asks for WLAN,
click the WLAN row with params.coordinate [500, 240] instead of params.index.
For browser search tasks, do not assume the browser address bar is empty.
Do not emit DONE for a browser search task until the requested query or URL
has been typed into the address bar in the current run.
If there is no annotation layer, click the browser address bar with
params.coordinate [580, 80], then use INPUT with the exact ASCII URL or query
text from the task. The OpenHarmony adapter will clear any existing address bar
text before typing.
"""
    if "OpenHarmony local-agent execution requirements" not in qwen_task.SYSTEM_PROMPT:
        qwen_task.SYSTEM_PROMPT = qwen_task.SYSTEM_PROMPT + coordinate_note

    if not getattr(qwen_task.QwenTask, "_guiagent_openharmony_patch", False):
        original_map_to_runner_actions = qwen_task.QwenTask._map_to_runner_actions

        def patched_map_to_runner_actions(self, action_data, bounds_list, step_index):
            action_type = str(action_data.get("action", "")).upper().strip()
            params = dict(action_data.get("params", {}) or {})
            has_coordinate = params.get("coordinate") is not None or params.get("position") is not None
            has_index = params.get("index") is not None
            task_text = str(getattr(self, "task_description", "")).lower()
            is_browser_search = "browser" in task_text and ("search" in task_text or "." in task_text)
            is_settings_task = "settings" in task_text or "wlan" in task_text or "wi-fi" in task_text or "wifi" in task_text

            def browser_search_text() -> str:
                text = " ".join(task_text.split())
                for marker in ("search for ", "search ", "query ", "look up ", "find "):
                    index = text.rfind(marker)
                    if index >= 0:
                        text = text[index + len(marker) :]
                        break
                text = re.split(
                    r"\s+(?:in|from|using|via|with)\s+(?:the\s+)?(?:address|search|browser)\b",
                    text,
                    maxsplit=1,
                    flags=re.I,
                )[0]
                return text.strip(" '\".,;:!?") or "openharmony"

            def browser_search_actions(search_text: str):
                click_action_data = {
                    "reasoning": "Focus the browser address bar before replacing any existing URL or query text.",
                    "action": "CLICK",
                    "params": {"coordinate": [580, 80]},
                }
                click_actions = original_map_to_runner_actions(self, click_action_data, bounds_list, step_index)
                clear_actions = [
                    {
                        "type": "clear_text",
                        "params": {
                            "maxChars": 80,
                            "reasoning": "Clear any existing browser address bar text before typing the task target.",
                        },
                    }
                ]
                input_action_data = {
                    "reasoning": "Type the requested browser search text into the address bar.",
                    "action": "INPUT",
                    "params": {"text": search_text},
                }
                input_actions = original_map_to_runner_actions(self, input_action_data, bounds_list, step_index)
                return click_actions + clear_actions + input_actions

            if is_settings_task and step_index == 1 and action_type != "OPEN_APP":
                patched_action_data = {
                    "reasoning": (
                        "Open Settings directly through the OpenHarmony app mapping instead of "
                        "searching launcher icons."
                    ),
                    "action": "OPEN_APP",
                    "params": {"app_name": "settings"},
                }
                return original_map_to_runner_actions(self, patched_action_data, bounds_list, step_index)

            if (
                is_settings_task
                and ("wlan" in task_text or "wi-fi" in task_text or "wifi" in task_text)
                and action_type in {"CLICK", "TAP"}
                and not bounds_list
                and has_index
                and not has_coordinate
            ):
                patched_action_data = dict(action_data)
                patched_params = {key: value for key, value in params.items() if key != "index"}
                patched_params["coordinate"] = [500, 240]
                patched_action_data["params"] = patched_params
                return original_map_to_runner_actions(self, patched_action_data, bounds_list, step_index)

            if (
                action_type in {"CLICK", "TAP"}
                and not bounds_list
                and has_index
                and not has_coordinate
                and is_browser_search
            ):
                patched_action_data = dict(action_data)
                patched_params = {key: value for key, value in params.items() if key != "index"}
                patched_params["coordinate"] = [580, 80]
                patched_action_data["params"] = patched_params
                return original_map_to_runner_actions(self, patched_action_data, bounds_list, step_index)

            if action_type in {"DONE", "FINISH"} and is_browser_search and step_index <= 2:
                actions = []
                if step_index == 1:
                    open_action_data = {
                        "reasoning": "Open the browser before executing the requested search.",
                        "action": "OPEN_APP",
                        "params": {"app_name": "browser"},
                    }
                    actions.extend(original_map_to_runner_actions(self, open_action_data, bounds_list, step_index))
                actions.extend(browser_search_actions(browser_search_text()))
                return actions

            if action_type in {"INPUT", "TYPE", "INPUT_TEXT"} and is_browser_search:
                search_text = str(
                    params.get("text")
                    or params.get("content")
                    or params.get("value")
                    or params.get("query")
                    or browser_search_text()
                )
                return browser_search_actions(search_text)

            return original_map_to_runner_actions(self, action_data, bounds_list, step_index)

        qwen_task.QwenTask._map_to_runner_actions = patched_map_to_runner_actions
        qwen_task.QwenTask._guiagent_openharmony_patch = True

    base_task.ACTION_TYPE_ALIASES["clear_text"] = "clear_text"
    base_task.ACTION_LABELS["clear_text"] = "Clear Text"
    if not getattr(base_task.BaseTask, "_guiagent_clear_text_patch", False):
        original_perform_action = base_task.BaseTask._perform_action

        def patched_perform_action(self, action_type, params):
            if str(action_type).lower() == "clear_text":
                max_chars = int(params.get("maxChars", params.get("max_chars", 80)))
                if hasattr(self.device, "clear_text"):
                    self.device.clear_text(max_chars=max_chars)
                else:
                    for _ in range(max(1, min(max_chars, 200))):
                        self.device.keyevent("DEL")
                        self.device.keyevent("FORWARD_DEL")
                return
            return original_perform_action(self, action_type, params)

        base_task.BaseTask._perform_action = patched_perform_action
        base_task.BaseTask._guiagent_clear_text_patch = True


async def send_command(websocket: WebSocket, command: AgentCommand) -> None:
    state.last_command = command
    state.record("command", state.mark_command_sent(command.id, command.action, command.params))
    await websocket.send_text(json.dumps(command.to_wire(), ensure_ascii=False))


async def send_wire_command(command: dict[str, Any]) -> None:
    if state.active_websocket is None:
        raise LocalAgentConnectionError("OpenHarmony local agent is not connected")
    state.last_command = AgentCommand(
        action=command["action"],
        params=command.get("params", {}),
        id=command["id"],
    )
    state.record("command", state.mark_command_sent(command["id"], command["action"], command.get("params", {})))
    await state.active_websocket.send_text(json.dumps(command, ensure_ascii=False))
