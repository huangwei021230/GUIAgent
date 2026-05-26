# GUI-Agent OpenHarmony Control Middleware

This workspace keeps OpenHarmony device control outside third-party agent
frameworks. MobiAgent and other runners should call the adapter layer here
instead of carrying HDC implementation details in their own source tree.

## Components

- `guiagent/controllers/openharmony_hdc.py`: PC-side OpenHarmony controller
  backed by `hdc`.
- `guiagent/adapters/mobiagent.py`: thin MobiAgent-compatible device adapter.
- `guiagent/memory.py`: task trajectory cache and HDC replay layer.
- `scripts/check_openharmony_primitives.py`: manual smoke test for device
  primitives.
- `scripts/run_qwen_openharmony_task.py`: Qwen/MobiAgent runner with optional
  trajectory memory.

## Supported Primitives

- screenshot
- click, long click, double click
- directional swipe and coordinate swipe
- text input, limited to English/ASCII without spaces for the current device IME
- start app, stop app
- back, home, generic key event
- UI hierarchy dump
- install and uninstall packages

## Environment

The controller follows the official HDC command surface: `list targets`, `shell`,
`file recv`, `install`, and `uninstall`. Set these variables when needed:

- `HDC_PATH`: path to `hdc`, for example DevEco Studio's toolchain binary.
- `HDC_DEVICE_ID`: target id used as `hdc -t <id>`.
- `HDC_SCREEN_SIZE`: fallback screen size, for example `1080x2340`.
- `HDC_DEFAULT_ABILITY`: ability used by `aa start`, default `EntryAbility`.

For server-side model calls, copy `.env.example` to `.env` and set
`DASHSCOPE_API_KEY`. The external MobiAgent runner uses Alibaba Cloud Bailian's
OpenAI-compatible endpoint with `QWEN_MODEL=qwen3.6-flash` by default, passing
screenshots as `image_url` message parts.

The current OpenHarmony input method used in testing does not support Chinese
text through `hdc shell uitest uiInput inputText`. Agent prompts and controller
validation therefore require input text to be English/ASCII without spaces. For
example, a task phrase like `OpenHarmony官网` should be entered as
`openharmony.cn`.

## Trajectory Memory

The Qwen runner can cache successful MobiAgent trajectories and replay them for
repeated tasks. This follows the Agent RR / Experience Memory idea while keeping
the cache outside MobiAgent source code.

```bash
python scripts/run_qwen_openharmony_task.py \
  --task "打开浏览器搜索OpenHarmony官网" \
  --memory-mode replay-or-run
```

Memory modes:

- `off`: never read or write trajectory memory.
- `record`: run MobiAgent and write a replayable memory entry after success.
- `replay`: only replay an existing memory entry; fail if no cache exists.
- `replay-or-run`: replay if cached, otherwise call MobiAgent and record success.

The default memory directory is `data/memory/openharmony`. Runtime traces and
memory files are ignored by git.

## Smoke Test

```bash
python scripts/check_openharmony_primitives.py --screenshot /tmp/ohos.png
python scripts/check_openharmony_primitives.py --tap 500 1200 --back
python scripts/check_openharmony_primitives.py --input "hello"
```

## MobiAgent Integration

Use the adapter as the device object passed into runner/task code:

```python
from guiagent.adapters import MobiAgentDeviceAdapter

device = MobiAgentDeviceAdapter(device_id="YOUR_HDC_TARGET")
device.screenshot("screen.png")
device.click(500, 1200)
device.input("hello")
```

No files under `third-party/MobiAgent` need to be changed for this controller.
