# GUIAgent-OH

OpenHarmony device-side local agent for the GUI-Agent project.

## What It Does

- Connects to a PC/cloud GUI-Agent server through WebSocket.
- Uploads device screen screenshots as JPEG base64 payloads.
- Receives server commands and returns structured execution results.
- Starts apps by `bundleName` and optional `abilityName`.
- Executes local click, long_click, swipe, input, back, home, and keyevent
  commands through the system-privileged native input executor.

## Screen Capture Permission

On OpenHarmony boards where system screen-capture authorization is available,
this SDK 13 build uses `@ohos.screenshot.save()` with:

```text
ohos.permission.CAPTURE_SCREEN
```

`CAPTURE_SCREEN` is a `system_grant` / `system_core` permission in SDK 13, so it
is not requested with an in-app permission dialog. The application must be built
and installed with a matching system/provision permission grant on the
OpenHarmony board. Periodic WebSocket screenshots and
`{"action":"screenshot","params":{"scope":"global_ui"}}` capture the current
foreground device screen after that grant is available. The app still keeps
`agent_ui` capture through `componentSnapshot` for diagnostics.

## Local Input Control

Cross-application input control is implemented in a native NAPI module backed by
SDK 13 `OH_Input` APIs from `multimodalinput/oh_input_manager.h`. The app must
be signed and provisioned as a system/debug app on the OpenHarmony board.

Implemented local controls:

- `click`
- `long_click`
- `swipe`
- `input`
- `back`
- `home`
- `keyevent`

Text input is currently constrained to English/ASCII without spaces because the
test input method does not handle Chinese text reliably.

## Message Protocol

See [docs/local-agent-protocol.md](docs/local-agent-protocol.md).

Example server command:

```json
{"type":"command","id":"cmd-1","action":"screenshot","params":{"scope":"global_ui"}}
```

Example start-app command:

```json
{
  "type": "command",
  "id": "cmd-2",
  "action": "start_app",
  "params": {
    "bundleName": "com.ohos.settings",
    "abilityName": "com.ohos.settings.MainAbility"
  }
}
```

## Build Notes

The app requests `ohos.permission.INTERNET` and `ohos.permission.CAPTURE_SCREEN`
in `entry/src/main/module.json5`.
Open it in DevEco Studio, sync dependencies, then build/run the `entry` module.

When testing on a real device, do not use `127.0.0.1` unless the WebSocket server
is running on the device itself. Use the PC LAN IP or an HDC reverse/forward
tunnel.
