# GUIAgent-Server

`GUIAgent-Server` is the FastAPI bridge between natural-language task callers,
the PC-side runner/controller layer, and the OpenHarmony local-agent app.

It is responsible for:

- accepting natural-language tasks
- maintaining the active OH WebSocket connection
- attaching `OpenHarmonyLocalAgentController` to that connection
- starting the MobiAgent/Qwen runner for `/task`
- forwarding runner-generated primitive commands to `GUIAgent-OH`
- collecting results and exposing `/state` for observation

It should not be confused with the OH local agent. The server plans and routes;
the local agent observes and acts.

## Architecture

```text
client script / API caller
  -> POST /task
  -> FastAPI ServerState
  -> GUIAgent-PC OpenHarmonyLocalAgentController
  -> MobiAgentDeviceAdapter
  -> MobiAgent TaskManager + Qwen
  -> controller primitive methods
  -> WebSocket command to GUIAgent-OH
  -> result back to runner and /state
```

Manual `POST /command` exists only for primitive debugging. End-to-end task
evaluation should use `POST /task` or `run_task.py`.

## Files

- `run_server.py`
  Starts the FastAPI/uvicorn server.
- `run_task.py`
  Submits a natural-language task and monitors `/state`. It does not send
  primitive actions itself.
- `guiagent_server/app.py`
  FastAPI app, WebSocket endpoint, task endpoint, runner launch, protocol
  history, and controller attachment.
- `guiagent_server/config.py`
  Environment settings.
- `guiagent_server/protocol.py`
  Server-side protocol models.
- `guiagent_server/qwen_planner.py`
  Earlier direct-planner helper. The current `/task` path uses the PC
  MobiAgent/Qwen runner.

## Configuration

The server reads `.env` from the repository root and then
`GUIAgent-Server/.env` if present.

Required model settings:

```env
DASHSCOPE_API_KEY=sk-...
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen3.6-flash
GUIAGENT_SERVER_TASK=Observe the current screen and choose the next useful action.
GUIAGENT_MEMORY_MODE=replay-or-run
GUIAGENT_MEMORY_DIR=data/memory/openharmony_local_agent
GUIAGENT_MEMORY_REPLAY_DELAY=0.2
GUIAGENT_MEMORY_MATCH_MODE=exact
GUIAGENT_MEMORY_REPLAY_LEVEL=all
GUIAGENT_MEMORY_EMBEDDING_THRESHOLD=0.45
GUIAGENT_MEMORY_RERANK_THRESHOLD=0.50
GUIAGENT_MEMORY_MAX_CANDIDATES=5
```

`QWEN_MODEL=qwen3.6-flash` is the current low-cost default.

## Task Memory and Replay

The server integrates the trajectory memory layer from `GUIAgent-PC`. This is
the local-agent version of the Agent RR / Experience Memory idea:

1. A first successful `/task` run calls MobiAgent/Qwen and writes `actions.json`
   in the trace directory.
2. The server normalizes and saves replayable actions into
   `GUIAGENT_MEMORY_DIR`.
3. Later runs of the same normalized task can execute that cached trajectory
   directly through `OpenHarmonyLocalAgentController`.
4. If replay fails in `replay-or-run`, the server falls back to the model and
   records the replay failure in the memory file.

Modes:

- `off`: disable memory.
- `record`: always call the model and record successful trajectories.
- `replay`: only replay memory; fail when no cache exists.
- `replay-or-run`: replay memory first, otherwise call the model and record.

Matching:

- `GUIAGENT_MEMORY_MATCH_MODE=exact`: use the normalized task hash. This is the
  safest mode and matches the earlier implementation.
- `GUIAGENT_MEMORY_MATCH_MODE=fuzzy`: retrieve candidates with a lightweight
  local task embedding, rerank them with token/domain evidence, and replay the
  best trajectory if it passes both thresholds. This is the AgentRR-like path for
  similar tasks such as `search openharmony.cn` and `visit openharmony.cn`.

Replay levels:

- `GUIAGENT_MEMORY_REPLAY_LEVEL=all`: replay all cached primitive actions,
  including cached click coordinates.
- `GUIAGENT_MEMORY_REPLAY_LEVEL=reasoning`: replay non-pointer primitives
  directly, but for click/long-click/double-click actions, send the cached
  reasoning plus the current screenshot to Qwen and execute the freshly grounded
  coordinate. If grounding fails, the replayer falls back to the cached
  coordinate so `replay-or-run` can still proceed.

`run_task.py` prints `source=memory_replay:<mode>` or
`source=model_run:<mode>` when the final runner result is available.

Example fuzzy/reasoning replay:

```bash
GUIAGENT_MEMORY_MODE=replay \
GUIAGENT_MEMORY_MATCH_MODE=fuzzy \
GUIAGENT_MEMORY_REPLAY_LEVEL=reasoning \
python3 GUIAgent-Server/run_task.py \
  --server-url http://127.0.0.1:8766 \
  "Open browser and visit openharmony.cn"
```

## Start the Server

```bash
python3 GUIAgent-Server/run_server.py --host 0.0.0.0 --port 8766
```

The OH app should connect to:

```text
ws://<PC_LAN_IP>:8766/agent
```

Current tested example:

```text
ws://192.168.60.146:8766/agent
```

If PC and OH are not routable, use an HDC reverse tunnel:

```bash
hdc rport tcp:8766 tcp:8766
```

Then set the OH app URL to:

```text
ws://127.0.0.1:8766/agent
```

## Run a Natural-Language Task

The recommended entry point is:

```bash
python3 GUIAgent-Server/run_task.py \
  --start-server \
  --task-timeout 300 \
  "Open browser and search openharmony.cn"
```

The script performs these steps:

1. optionally starts `run_server.py`
2. waits for `/health`
3. waits until `agentConnected=true`
4. posts the natural-language task to `/task`
5. polls `/state` until the runner returns a result or times out

It does not call `/command` and does not decide `click` or `input` actions.

## Compare Model Run vs Memory Replay

Use `compare_memory_replay.py` to benchmark a task once through the model and
once through trajectory memory:

```bash
python3 GUIAgent-Server/compare_memory_replay.py \
  --start-oh-agent \
  --memory-match-mode fuzzy \
  --memory-replay-level reasoning \
  --task-timeout 300 \
  "Open browser and search openharmony.cn"
```

The script starts the server twice on the same port:

- `GUIAGENT_MEMORY_MODE=record`: force a model/MobiAgent run and record the
  successful trajectory.
- `GUIAGENT_MEMORY_MODE=replay`: force memory replay only.

It writes `comparison.json` plus per-run server logs under
`data/traces/memory_compare/<timestamp>/`. Stop any already running server on
the target port before using this script, because memory mode is read when the
server process starts.

## APIs

### `GET /health`

Returns server/model/local-agent connection status.

Example:

```json
{"ok":true,"agentConnected":true,"model":"qwen3.6-flash","task":"..."}
```

### `POST /task`

Starts a natural-language task through the PC runner.

```bash
curl -X POST http://127.0.0.1:8766/task \
  -H 'content-type: application/json' \
  -d '{"task":"Open browser and search openharmony.cn"}'
```

### `GET /state`

Returns task, runner status, last command, last result, runner result, and
recent protocol history. This is the main debugging endpoint.

### `POST /command`

Manually sends one primitive command to the connected OH local agent. Use this
only for debugging the local-agent primitive layer.

```bash
curl -X POST http://127.0.0.1:8766/command \
  -H 'content-type: application/json' \
  -d '{"action":"back","params":{}}'
```

### `WS /agent`

WebSocket endpoint used by `GUIAgent-OH`.

## Runner Behavior

`POST /task` calls `execute_mobiagent_task()` in `app.py`.

That function:

- creates a `MobiAgentDeviceAdapter` backed by the connected local-agent controller
- attempts trajectory replay when memory mode is `replay` or `replay-or-run`
- checks `DASHSCOPE_API_KEY` only if a model run is needed
- patches the MobiAgent Qwen prompt with OpenHarmony local-agent notes
- creates a trace directory under `GUIAgent-PC/traces/server_pc_runner`
- starts MobiAgent `TaskManager`
- writes `server_runner_result.json`
- records successful trajectories when memory mode is `record` or `replay-or-run`

The server tracks the result in `runnerStatus` and `runnerResult`.

## Common Failure Modes

- `agentConnected=false`
  The OH app has not connected. Check the WebSocket URL and LAN routing.
- `OpenHarmony local agent is not connected`
  `/task` was submitted before the OH app connected.
- `DASHSCOPE_API_KEY is required`
  `.env` is missing or not loaded.
- repeated `/health` logs
  `run_task.py` is waiting for the OH app connection.
- `utils.parse_omni` warning
  MobiAgent optional UI-bounds parsing is unavailable. Screenshot-based
  multimodal coordinate planning may still work.

## Security

Do not expose this server publicly without authentication. Once the OH local
agent is connected, commands can control the foreground device UI.
