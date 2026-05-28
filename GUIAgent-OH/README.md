# GUIAgent-OH

`GUIAgent-OH` is the OpenHarmony device-side local-agent application. It is not
the planner. It is the trusted device endpoint responsible for screenshots,
local action execution, WebSocket communication, and visible execution results.

## Responsibilities

- Connect to the PC/cloud server through WebSocket.
- Send `hello`, heartbeat, screenshot, status, result, and error messages.
- Capture the foreground UI screenshot for model observation.
- Receive server-generated commands.
- Execute local actions on the OpenHarmony device.
- Display connection state, latest execution result, recent results, and runtime
  logs in the app UI.

## Runtime Flow

```text
GUIAgent-Server
  -> WebSocket command
  -> AgentClient
  -> ActionExecutor
  -> InputExecutor / ScreenProvider / startAbility
  -> WebSocket result
```

The UI entry is [Index.ets](entry/src/main/ets/pages/Index.ets). It creates the
`ActionExecutor`, starts `AgentClient`, and renders the connection/result panels.

## Main Modules

- `entry/src/main/ets/agent/AgentClient.ets`
  WebSocket client, message parsing, heartbeat, command dispatch, and result
  sending.
- `entry/src/main/ets/agent/ActionExecutor.ets`
  Action router for `screenshot`, `start_app`, `click`, `swipe`, `input`,
  `back`, `home`, `keyevent`, `wait`, and `ping`.
- `entry/src/main/ets/agent/ScreenProvider.ets`
  Global screenshot through SDK 13 system screenshot API, plus agent UI
  component snapshot for diagnostics.
- `entry/src/main/ets/agent/input/InputExecutor.ets`
  Pluggable local action executor interface.
- `entry/src/main/ets/agent/input/SystemInputExecutor.ets`
  Current default executor. It uses SDK 13
  `@ohos.multimodalInput.inputEventClient` to inject touch and key events.
- `entry/src/main/ets/agent/input/LocalNativeInputExecutor.ets`
  Earlier native-wrapper executor kept as a fallback/reference.
- `entry/src/main/ets/agent/input/AccessibilityInputExecutor.ets`
  Accessibility executor path kept for comparison; current API 13 testing did
  not rely on it as the primary cross-app control path.
- `entry/src/main/ets/model/AgentProtocol.ets`
  Shared OH-side protocol type definitions.

## Supported Commands

- `screenshot`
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

`install` and `uninstall` are intentionally not supported as protocol commands.
Tasks that need uninstall behavior should use GUI actions such as long press and
confirmation clicks.

## Permissions

The local agent requires system-level capabilities on the OpenHarmony board.
Relevant permissions in `entry/src/main/module.json5` include:

- `ohos.permission.INTERNET`
- `ohos.permission.CAPTURE_SCREEN`
- `ohos.permission.INJECT_INPUT_EVENT`
- `ohos.permission.START_ABILITIES_FROM_BACKGROUND`

`CAPTURE_SCREEN` and `INJECT_INPUT_EVENT` are not ordinary third-party app
permissions. They require a board/profile/signing setup that grants the
application system privileges. In current testing the app is signed as a
system-core debug application.

## Input Execution

`SystemInputExecutor` implements:

- touch down/up for click and long click
- touch down/move/up for swipe
- key down/up for `back`, `home`, `enter`, and ASCII text input

Text input is limited to English/ASCII in the current task setup because the
test input method is not stable for Chinese text injection. Use inputs such as
`openharmony.cn`, not Chinese search phrases.

## Server URL

The UI has an editable WebSocket URL field. The default is currently set in
[Index.ets](entry/src/main/ets/pages/Index.ets):

```text
ws://192.168.60.146:8766/agent
```

Use the current PC LAN IP when PC and OH are on the same network. If not, create
an HDC reverse tunnel:

```bash
hdc rport tcp:8766 tcp:8766
```

Then use:

```text
ws://127.0.0.1:8766/agent
```

## Build and Install

From the repository root:

```bash
cd GUIAgent-OH
JAVA_HOME=/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home \
  /Applications/DevEco-Studio.app/Contents/tools/hvigor/hvigor/bin/hvigor.js \
  assembleApp --no-daemon

hdc install -r entry/build/default/outputs/default/entry-default-signed.hap
```

You can also open the project in DevEco Studio and run the `entry` module.

## UI Design

The app UI is operational rather than decorative:

- connection status pill at the top
- editable server URL
- `Connect`, `Send Shot`, and `Close` controls
- `Execution Result` panel showing the latest action, OK/ERR state, message,
  params, and result data
- `Recent Results` list for the last few commands
- runtime log for connection and protocol diagnostics

## Protocol

The WebSocket protocol is documented in
[docs/local-agent-protocol.md](docs/local-agent-protocol.md).
