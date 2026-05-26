# GUIAgent-OH

OpenHarmony device-side local agent for the GUI-Agent project.

## What It Does

- Connects to a PC/cloud GUI-Agent server through WebSocket.
- Uploads local agent UI screenshots as JPEG base64 payloads.
- Receives server commands and returns structured execution results.
- Starts apps by `bundleName` and optional `abilityName`.
- Reports restricted global-control actions explicitly instead of silently
  pretending they succeeded.

## Current Permission Boundary

This implementation runs as a normal Stage/ArkTS application. Normal third-party
apps can capture their own UI component through `componentSnapshot`, but cannot
reliably capture the full system UI or inject arbitrary cross-application
click/swipe/input events without extra authorization.

Global actions currently return `unsupported`:

- `click`
- `swipe`
- `input`
- `back`
- `home`

To make these real local-device controls, replace `ActionExecutor` with an
AccessibilityExtension or system-privileged executor and gate it behind explicit
user authorization.

## Message Protocol

See [docs/local-agent-protocol.md](docs/local-agent-protocol.md).

Example server command:

```json
{"type":"command","id":"cmd-1","action":"screenshot","params":{"scope":"agent_ui"}}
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

The app requests `ohos.permission.INTERNET` in `entry/src/main/module.json5`.
Open it in DevEco Studio, sync dependencies, then build/run the `entry` module.

When testing on a real device, do not use `127.0.0.1` unless the WebSocket server
is running on the device itself. Use the PC LAN IP or an HDC reverse/forward
tunnel.
