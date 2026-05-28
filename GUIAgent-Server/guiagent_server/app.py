"""FastAPI app for the OpenHarmony local-agent server."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
import sys
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from .config import settings
from .protocol import AgentAction, AgentCommand, Screenshot


REPO_ROOT = Path(__file__).resolve().parents[2]
GUIAGENT_PC_ROOT = REPO_ROOT / "GUIAgent-PC"
MOBIAGENT_RUNNER = REPO_ROOT / "third-party" / "MobiAgent" / "runner"
for path in (GUIAGENT_PC_ROOT, MOBIAGENT_RUNNER):
    path_text = str(path)
    if path_text not in sys.path:
        sys.path.insert(0, path_text)

from guiagent.adapters import MobiAgentDeviceAdapter
from guiagent.controllers import LocalAgentConnectionError, OpenHarmonyLocalAgentController
from guiagent.memory import TrajectoryMemoryStore, TrajectoryReplayer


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

    def record(self, event: str, payload: dict[str, Any]) -> None:
        self.history.append(
            {
                "time": datetime.now().isoformat(timespec="seconds"),
                "event": event,
                "payload": summarize_payload(payload),
            }
        )
        self.history = self.history[-50:]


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
    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        state.record("bad_json", {"raw": raw[:300]})
        return

    msg_type = str(message.get("type", "unknown"))
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}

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
        state.record("result", payload)
        return

    if msg_type == "error":
        state.last_result = summarize_payload(message)
        state.controller.handle_result(message)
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
    import providers.qwen.qwen_task as qwen_task

    coordinate_note = """

## OpenHarmony local-agent execution requirements
The current OpenHarmony backend is controlled through a device-side local agent.
When no UI element index is available, do not output index-based CLICK or INPUT.
Use coordinate actions instead. In Qwen action JSON, coordinates remain in the
MobiAgent 0-1000 relative coordinate system; the runner converts them to
absolute screenshot pixels before calling the local-agent controller.
OPEN_APP is supported for common app names such as settings and browser.
The current input method only supports English/ASCII text without spaces.
"""
    if "OpenHarmony local-agent execution requirements" not in qwen_task.SYSTEM_PROMPT:
        qwen_task.SYSTEM_PROMPT = qwen_task.SYSTEM_PROMPT + coordinate_note


async def send_command(websocket: WebSocket, command: AgentCommand) -> None:
    state.last_command = command
    state.record("command", asdict(command))
    await websocket.send_text(json.dumps(command.to_wire(), ensure_ascii=False))


async def send_wire_command(command: dict[str, Any]) -> None:
    if state.active_websocket is None:
        raise LocalAgentConnectionError("OpenHarmony local agent is not connected")
    state.last_command = AgentCommand(
        action=command["action"],
        params=command.get("params", {}),
        id=command["id"],
    )
    state.record("command", command)
    await state.active_websocket.send_text(json.dumps(command, ensure_ascii=False))


def summarize_payload(value: Any) -> Any:
    if isinstance(value, dict):
        summarized: dict[str, Any] = {}
        for key, item in value.items():
            if key == "base64" and isinstance(item, str):
                summarized["base64Bytes"] = len(item)
            else:
                summarized[key] = summarize_payload(item)
        return summarized
    if isinstance(value, list):
        return [summarize_payload(item) for item in value]
    return value
