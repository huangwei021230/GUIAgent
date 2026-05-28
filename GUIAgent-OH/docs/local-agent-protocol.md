# GUIAgent-OH Local Agent Protocol

`GUIAgent-OH` is the device-side app in the end-cloud GUI-Agent design. It keeps
device observation and action execution behind a small WebSocket protocol, so the
PC-side controller/runner can run model inference and task planning outside the
device.

## Transport

- Client: OpenHarmony app
- Server: PC/cloud GUI-Agent service
- Default URL in the app: `ws://192.168.x.x:8766/agent`
- Encoding: UTF-8 JSON text frames

The app sends:

```json
{"type":"hello","timestamp":1710000000000,"payload":{"agent":"GUIAgent-OH","protocolVersion":1}}
```

Heartbeat:

```json
{"type":"heartbeat","timestamp":1710000000000,"payload":{"connected":true}}
```

Screenshot result:

```json
{
  "type": "screenshot",
  "timestamp": 1710000000000,
  "payload": {
    "status": "ok",
    "scope": "global_ui",
    "mime": "image/jpeg",
    "width": 720,
    "height": 1280,
    "base64": "..."
  }
}
```

## Server Commands

Commands are sent from the server to the app:

```json
{"type":"command","id":"cmd-1","action":"screenshot","params":{"scope":"global_ui"}}
```

Supported actions in this implementation:

- `screenshot`: captures the foreground device screen (`global_ui`) through
  SDK 13 `@ohos.screenshot.save()` after the system-granted
  `ohos.permission.CAPTURE_SCREEN` permission is available. `agent_ui` still
  captures the app's own root component for diagnostics.
- `start_app`: starts another ability by `bundleName` and optional `abilityName`.
- `click`: taps screen coordinates through the system-privileged native
  input-event executor.
- `long_click`: presses and holds screen coordinates through system input events;
  uninstall-style workflows should use this plus confirmation clicks rather than
  a direct protocol-level uninstall command.
- `swipe`: swipes between screen coordinates through system input events.
- `input`: injects ASCII text through system key events.
- `back`: presses the system Back key through system key events.
- `home`: presses the system Home key through system key events.
- `keyevent`: triggers a numeric key code through system key events; currently
  used by the PC runner for `ENTER`.
- `wait`: waits for `milliseconds`.
- `ping`: returns `pong`.

Local control currently uses SDK 13 `@ohos.multimodalInput.inputEventClient`
inside `SystemInputExecutor`. It requires a board image, Full SDK, signing
profile, and permission setup that allow this app to use system input injection
APIs. `install` and `uninstall` are intentionally not protocol operations.

Result format:

```json
{
  "type": "result",
  "id": "cmd-1",
  "timestamp": 1710000000000,
  "payload": {
    "ok": true,
    "action": "screenshot",
    "message": "ok",
    "data": {}
  }
}
```

## Security Notes

- Only connect to a trusted server address.
- Do not expose the WebSocket server on a public network without authentication.
- Global input injection should be gated by explicit user authorization and task
  scoping before exposing it beyond a trusted development board.
