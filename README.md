# GUIAgent for OpenHarmony

This repository implements an end-cloud GUI-Agent framework for OpenHarmony
devices. The server side runs task planning, model calls, runner integration,
and controller adaptation. The device side runs an OpenHarmony local-agent app
that captures screenshots, receives action commands, executes local control, and
returns structured results.

The current implementation keeps third-party frameworks such as MobiAgent under
`third-party/` and avoids invasive changes to their source. OpenHarmony support
is implemented as a middleware/controller layer in this repository.

## Repository Layout

- `GUIAgent-OH/`: OpenHarmony local-agent application. It owns WebSocket
  communication, screenshot capture, local action execution, status display, and
  execution-result visualization.
- `GUIAgent-Server/`: FastAPI server. It accepts natural-language tasks, starts
  the PC runner, bridges the runner/controller to the OH local agent, and exposes
  debug APIs.
- `GUIAgent-PC/`: PC-side controller and adapter layer. It contains both the HDC
  controller for primitive validation and the local-agent controller used by the
  server workflow.
- `third-party/MobiAgent/`: upstream MobiAgent checkout. This repository calls
  into it through adapters instead of modifying it directly.
- `data/`: local runtime data such as trajectory memory.

## Current Architecture

The intended task path is:

```text
natural language task
  -> GUIAgent-Server /task
  -> GUIAgent-PC runner and Qwen/MobiAgent planner
  -> OpenHarmonyLocalAgentController
  -> WebSocket command
  -> GUIAgent-OH local agent
  -> screenshot/action/result on device
  -> server state and trace output
```

The local agent is not the planner. It is the trusted device endpoint that
observes and acts. The model and runner should decide actions from screenshots;
manual `/command` calls are only for debugging primitives.

## Implemented Capabilities

Device observation:

- Global UI screenshot through SDK 13 system screenshot API.
- Agent UI screenshot for local diagnostics.
- Structured WebSocket result and status reporting.

Device control:

- `start_app`
- `click`
- `long_click`
- `swipe`
- `input`
- `back`
- `home`
- `keyevent`
- `wait`
- `ping`

`install` and `uninstall` are intentionally not local-agent protocol actions.
Uninstall-style workflows should be performed through GUI operations such as
long press and confirmation clicks.

## Model and Runner

The current server runner uses Qwen through Alibaba Cloud Bailian's
OpenAI-compatible API. Configure it in `.env`:

```env
DASHSCOPE_API_KEY=sk-...
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen3.6-flash
GUIAGENT_SERVER_TASK=Observe the current screen and choose the next useful action.
```

Screenshots are passed to the multimodal model as image inputs by the MobiAgent
Qwen provider. The OpenHarmony prompt patch asks the model to use coordinate
actions when no UI element index is available.

## Network Setup

The OpenHarmony app connects to the server through WebSocket:

```text
ws://<PC_LAN_IP>:8766/agent
```

Check the current PC IP:

```bash
ifconfig | rg "inet 192\.168|inet 10\.|inet 172\."
```

Check the OpenHarmony device IP:

```bash
hdc shell ifconfig
```

The two devices must be routable. If they are not on the same LAN, use an HDC
reverse tunnel during development:

```bash
hdc rport tcp:8766 tcp:8766
```

Then set the OH app URL to:

```text
ws://127.0.0.1:8766/agent
```

## Run a Natural-Language Task

1. Build and install the OpenHarmony app from `GUIAgent-OH/`.
2. Start the OH app and make sure it connects to the server URL.
3. Run the natural-language task helper:

```bash
python3 GUIAgent-Server/run_task.py \
  --start-server \
  --task-timeout 300 \
  "Open browser and search openharmony.cn"
```

The helper does not send primitive actions itself. It starts or contacts the
server, waits for the OH local agent, posts `/task`, and polls `/state`. The
server-side runner/model is responsible for generating the action sequence.

## Task Memory and Replay

The server path now reuses the Agent RR / Experience Memory idea for repeated
OpenHarmony tasks. A successful model run writes a replayable primitive
trajectory. Later runs can replay cached actions directly through the
local-agent controller before falling back to Qwen.

Configuration:

```env
GUIAGENT_MEMORY_MODE=replay-or-run
GUIAGENT_MEMORY_DIR=data/memory/openharmony_local_agent
GUIAGENT_MEMORY_REPLAY_DELAY=0.2
GUIAGENT_MEMORY_MATCH_MODE=exact
GUIAGENT_MEMORY_REPLAY_LEVEL=all
GUIAGENT_MEMORY_EMBEDDING_THRESHOLD=0.45
GUIAGENT_MEMORY_RERANK_THRESHOLD=0.50
```

Modes:

- `off`: never use memory.
- `record`: always run the model and record successful trajectories.
- `replay`: only replay an existing trajectory and fail if no cache exists.
- `replay-or-run`: replay if cached; otherwise run the model and record success.

`GUIAGENT_MEMORY_MATCH_MODE=exact` uses the normalized task hash. The optional
`fuzzy` mode retrieves candidate trajectories with a local embedding and then
reranks them with task-token/domain evidence, so similar requests can reuse the
same successful trace. `GUIAGENT_MEMORY_REPLAY_LEVEL=reasoning` reuses cached
reasoning for pointer actions and asks Qwen to ground those clicks on the
current screenshot; `all` replays cached primitive coordinates directly.

When replay succeeds, the server returns `source=memory_replay` in
`runnerResult`, avoiding a model call and reducing repeated-task latency. When
replay fails in `replay-or-run`, the server records the failure and falls back
to the model runner.

Useful server endpoints:

- `GET /health`: server/model/local-agent connection status.
- `POST /task`: start a natural-language task.
- `GET /state`: inspect recent commands, results, and runner status.
- `POST /command`: manual primitive debug only.

## Verified Cases

The project has manually verified these OpenHarmony local-agent paths:

- Browser flow: open browser, input `openharmony.cn`, navigate to the
  OpenHarmony website.
- Settings flow: open Settings, return to the top-level list, enter WLAN, and
  observe the WLAN state.
- Local execution UI: OH app displays latest execution result, recent results,
  and runtime logs.

The correct final evaluation path should be the `/task` natural-language flow,
not manual primitive injection.

## Security and Permission Model

Global screenshot and input injection are high-privilege operations. The current
device app is intended for a trusted OpenHarmony board with system signing,
Full SDK, and appropriate system permission grants.

Important permissions include:

- `ohos.permission.INTERNET`
- `ohos.permission.CAPTURE_SCREEN`
- `ohos.permission.INJECT_INPUT_EVENT`
- `ohos.permission.START_ABILITIES_FROM_BACKGROUND`

Do not expose the server to an untrusted network without authentication and task
scoping. The WebSocket endpoint can control the foreground device UI once the
local agent is connected.

## Development Notes

- `GUIAgent-OH/build-profile.json5` contains local signing configuration and
  should usually not be committed.
- Runtime traces under `GUIAgent-PC/traces/` and generated memory under `data/`
  are local artifacts.
- The current tested input path supports English/ASCII text. Chinese text input
  depends on the device IME and is not treated as stable in this project.
