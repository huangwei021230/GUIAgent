# GUIAgent-PC

`GUIAgent-PC` contains the PC-side controller and adapter layer for
OpenHarmony. It is the compatibility layer between agent frameworks such as
MobiAgent and the actual device backend.

The main design goal is to keep OpenHarmony-specific control outside
`third-party/MobiAgent`, so the same middle layer can later support other
GUI-Agent frameworks.

## Controller Backends

### HDC Controller

[openharmony_hdc.py](guiagent/controllers/openharmony_hdc.py) talks directly to
the device through HDC. It is useful for primitive validation, debugging, and
trace collection.

Typical capabilities:

- screenshot through `snapshot_display`
- click, long click, swipe, text input, key events
- start/stop apps
- UI hierarchy dump
- package install/uninstall for PC-side validation

This path can run over USB or HDC TCP. It is not the final local-agent
architecture, but it is useful for validating primitive behavior.

### Local-Agent Controller

[openharmony_local_agent.py](guiagent/controllers/openharmony_local_agent.py)
does not call HDC for actions. It sends commands through the
`GUIAgent-Server` WebSocket bridge to `GUIAgent-OH`.

This is the controller used by the end-cloud local-agent workflow:

```text
MobiAgent runner
  -> MobiAgentDeviceAdapter
  -> OpenHarmonyLocalAgentController
  -> GUIAgent-Server
  -> GUIAgent-OH
```

Supported local-agent operations:

- screenshot
- click
- long click
- double click
- swipe
- input text
- keyevent
- back
- home
- start app

`install` and `uninstall` are not local-agent operations.

## MobiAgent Adapter

[mobiagent.py](guiagent/adapters/mobiagent.py) exposes a MobiAgent-compatible
device object. The runner can call familiar methods such as `screenshot`,
`click`, `swipe`, `input`, and `start_app`, while the underlying controller can
be HDC or local-agent based.

The server uses:

```python
device = MobiAgentDeviceAdapter(controller=state.controller)
```

where `state.controller` is an `OpenHarmonyLocalAgentController` attached to the
currently connected OH app WebSocket.

## App Mapping

The local-agent controller maps common names to OpenHarmony bundles:

- `settings` / `设置` -> `com.ohos.settings`
- `browser` / `浏览器` -> `org.ohos.browser.cm`

Known ability overrides:

- `com.ohos.settings` -> `com.ohos.settings.MainAbility`
- `org.ohos.browser.cm` -> `MainAbility`

These mappings are intentionally kept outside MobiAgent so they can be reused by
other frameworks.

## Trajectory Memory

[memory.py](guiagent/memory.py) implements a lightweight trajectory memory and
replay mechanism inspired by Agent RR / Experience Memory.

Modes:

- `off`: disable memory
- `record`: run and store successful trajectories
- `replay`: only replay a cached trajectory
- `replay-or-run`: replay if present, otherwise run and record

This is used by both:

- `scripts/run_qwen_openharmony_task.py` for PC-side HDC experiments
- `GUIAgent-Server` for the local-agent `/task` workflow

In the server workflow, successful model runs save `actions.json` into
`GUIAGENT_MEMORY_DIR`. Repeated tasks can then replay cached actions through
`OpenHarmonyLocalAgentController` without another model call. Replay success and
failure counts are written back into each memory file for later analysis.

The current implementation supports two retrieval modes:

- `exact`: normalized task text is hashed and used as the cache key.
- `fuzzy`: task text is embedded with a dependency-free hashing embedder,
  candidate trajectories are recalled by cosine similarity, then a lexical
  reranker checks token/domain overlap before replay.

It also supports two replay levels:

- `all`: replay every cached primitive action exactly as stored.
- `reasoning`: replay cached reasoning for pointer actions and let a pluggable
  grounder map the target back to the current screenshot before clicking.

This keeps the AgentRR-like ideas outside `third-party/MobiAgent`: MobiAgent
still produces traces, while `GUIAgent-PC` owns retrieval, reranking, and replay.

## Scripts

- `scripts/check_openharmony_primitives.py`
  Quick HDC primitive smoke test.
- `scripts/run_qwen_openharmony_task.py`
  Direct PC-side Qwen/MobiAgent task runner, with optional trajectory memory.
- `scripts/serve_oh_local_agent.py`
  Earlier local-agent bridge/debug server path.
- `scripts/switch_hdc_tcp.py`
  Helper for HDC TCP mode.

The preferred end-cloud task entry now lives in `GUIAgent-Server/run_task.py`.

## Tests

Run focused controller tests:

```bash
PYTHONPATH=GUIAgent-PC .venv/bin/python -m unittest \
  GUIAgent-PC/tests/test_openharmony_local_agent_controller.py
```

Other tests:

```bash
PYTHONPATH=GUIAgent-PC .venv/bin/python -m unittest discover GUIAgent-PC/tests
```

## Input Limitations

Current device testing treats text input as English/ASCII only. Chinese text
input depends on the device IME and is not reliable enough for repeatable
automation.
