# GUIAgent-OH Local Agent Protocol

`GUIAgent-OH` is the device-side app in the end-cloud GUI-Agent design. It keeps
device observation and action execution behind a small WebSocket protocol, so the
server can run model inference and task planning outside the device.

## Transport

- Client: OpenHarmony app
- Server: PC/cloud GUI-Agent service
- Default URL in the app: `ws://127.0.0.1:8766/agent`
- Encoding: UTF-8 JSON text frames

The app sends:

```json
{"type":"hello","timestamp":1710000000000,"payload":{"agent":"GUIAgent-OH","protocolVersion":1}}
```

Heartbeat:

```json
{"type":"heartbeat","timestamp":1710000000000,"payload":{"connected":true}}
```

Screenshot upload:

```json
{
  "type": "screenshot",
  "timestamp": 1710000000000,
  "payload": {
    "status": "ok",
    "scope": "agent_ui",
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
{"type":"command","id":"cmd-1","action":"screenshot","params":{"scope":"agent_ui"}}
```

Supported actions in this implementation:

- `screenshot`: captures the app's own root component (`agent_ui`). `global_ui`
  is reported as unsupported until screen-capture authorization or a privileged
  implementation is added.
- `start_app`: starts another ability by `bundleName` and optional `abilityName`.
- `wait`: waits for `milliseconds`.
- `ping`: returns `pong`.

Restricted actions:

- `click`
- `swipe`
- `input`
- `back`
- `home`

These require an AccessibilityExtension or system-privileged executor for global
cross-application control. The current app returns an explicit unsupported result
instead of silently pretending to execute them.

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
  scoping before replacing the restricted executor.
