# GUIAgent Server

FastAPI server for the OpenHarmony local-agent app. It bridges external task
callers, the `GUIAgent-PC` controller/runner layer, and the `GUIAgent-OH`
on-device WebSocket local agent.

The server does not directly plan actions from screenshots. `POST /task` starts
the `GUIAgent-PC` MobiAgent/Qwen runner with an `OpenHarmonyLocalAgentController`.
That controller translates runner primitives such as screenshot, click,
long_click, swipe, input, back, home, and start_app into WebSocket commands sent
to `GUIAgent-OH`. Install and uninstall are intentionally not local-agent
protocol operations; uninstall-style tasks should be executed through GUI
actions such as long_click and confirmation clicks.

## Run

Install dependencies:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r GUIAgent-Server/requirements.txt
```

Run the server:

```bash
python3 GUIAgent-Server/run_server.py --host 0.0.0.0 --port 8766
```

The OpenHarmony app should connect to:

```text
ws://<PC_LAN_IP>:8766/agent
```

For the current machine, the LAN IP previously detected was:

```text
192.168.60.126
```

## Configuration

The server reads the repository root `.env` first, then `GUIAgent-Server/.env`
if present. Required model settings for the PC runner:

```env
DASHSCOPE_API_KEY=sk-...
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen3.6-flash
GUIAGENT_SERVER_TASK=Observe the screen and choose the next action.
```

## API

- `GET /health`: server and model status.
- `POST /task`: start a natural-language task through the `GUIAgent-PC` runner.
- `POST /command`: manually send one primitive command to the connected local agent.
- `GET /state`: inspect recent protocol history.
- `WS /agent`: OpenHarmony local-agent protocol.

Example task update:

```bash
curl -X POST http://127.0.0.1:8766/task \
  -H 'content-type: application/json' \
  -d '{"task":"Open browser and search openharmony.cn"}'
```

Manual primitive test:

```bash
curl -X POST http://127.0.0.1:8766/command \
  -H 'content-type: application/json' \
  -d '{"action":"back","params":{}}'
```
