"""OpenHarmony controller backend implemented with HDC commands.

This module is intentionally independent from MobiAgent. Framework-specific
code should wrap this controller instead of modifying third-party runners.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence


class HdcCommandError(RuntimeError):
    """Raised when an HDC command exits unsuccessfully."""


class HdcConnectionStrategy:
    """Connection policy for an HDC-backed controller."""

    def ensure_connected(self, controller: "OpenHarmonyHdcController") -> None:
        raise NotImplementedError


@dataclass
class UsbHdcConnectionStrategy(HdcConnectionStrategy):
    """Use HDC's default USB target handling."""

    def ensure_connected(self, controller: "OpenHarmonyHdcController") -> None:
        return


@dataclass
class TcpHdcConnectionStrategy(HdcConnectionStrategy):
    """Connect HDC to an OpenHarmony device over TCP/IP."""

    host: str
    port: int = 8710
    enable_from_usb: bool = False
    connect_timeout: float = 15
    _enabled_from_usb: bool = field(default=False, init=False, repr=False)

    @property
    def target(self) -> str:
        return f"{self.host}:{self.port}"

    def ensure_connected(self, controller: "OpenHarmonyHdcController") -> None:
        if self.enable_from_usb and not self._enabled_from_usb:
            controller._run_raw(["tmode", "port", self.port], timeout=self.connect_timeout, target=True)
            self._enabled_from_usb = True
            time.sleep(2)

        output = controller._run_raw(["tconn", self.target], timeout=self.connect_timeout, target=False, check=False)
        lowered = output.lower()
        if "failed" in lowered or "fail" in lowered or "error" in lowered:
            raise HdcCommandError(f"Failed to connect HDC TCP target {self.target}: {output}")
        controller.device_id = self.target


DEFAULT_APP_PACKAGES = {
    "设置": "com.ohos.settings",
    "settings": "com.ohos.settings",
    "Settings": "com.ohos.settings",
    "天气": "com.huawei.hmsapp.totemweather",
    "weather": "com.huawei.hmsapp.totemweather",
    "图库": "com.ohos.photos",
    "photos": "com.ohos.photos",
    "日历": "com.ohos.calendar",
    "calendar": "com.ohos.calendar",
    "文件管理": "com.ohos.UserFile.ExternalFileManager",
    "files": "com.ohos.UserFile.ExternalFileManager",
    "信息": "com.ohos.mms",
    "messages": "com.ohos.mms",
    "备忘录": "com.ohos.note",
    "notes": "com.ohos.note",
    "华为商城": "com.huawei.hmos.vmall",
    "携程": "com.ctrip.harmonynext",
    "携程旅行": "com.ctrip.harmonynext",
    "飞猪": "com.fliggy.hmos",
    "飞猪旅行": "com.fliggy.hmos",
    "同程": "com.tongcheng.hmos",
    "同程旅行": "com.tongcheng.hmos",
    "高德地图": "com.amap.hmapp",
    "微信": "com.tencent.wechat",
    "淘宝": "com.taobao.taobao4hmos",
    "京东": "com.jd.hm.mall",
    "小红书": "com.xingin.xhs_hos",
    "哔哩哔哩": "yylx.danmaku.bili",
}

APP_BUNDLE_CANDIDATES = {
    "浏览器": ["com.huawei.hmos.browser", "com.ohos.browser", "com.huawei.browser"],
    "browser": ["com.huawei.hmos.browser", "com.ohos.browser", "com.huawei.browser"],
    "Browser": ["com.huawei.hmos.browser", "com.ohos.browser", "com.huawei.browser"],
}

APP_SEARCH_KEYWORDS = {
    "浏览器": ["browser"],
    "browser": ["browser"],
    "Browser": ["browser"],
}


KEY_ALIASES = {
    "BACK": "Back",
    "HOME": "Home",
    "POWER": "Power",
    "ENTER": "2054",
    "KEYCODE_ENTER": "2054",
    "DEL": "2055",
    "DELETE": "2055",
    "BACKSPACE": "2055",
    "KEYCODE_DEL": "2055",
    "FORWARD_DEL": "2071",
    "KEYCODE_FORWARD_DEL": "2071",
}


@dataclass
class OpenHarmonyHdcController:
    """PC-side OpenHarmony control backend.

    It provides the primitive actions expected by GUI agents: screenshot,
    click, long click, double click, swipe, text input, app start/stop,
    back/home key events, hierarchy dump, install, and uninstall.
    """

    device_id: str | None = None
    hdc_path: str = "hdc"
    connection_mode: str = "usb"
    tcp_host: str | None = None
    tcp_port: int = 8710
    tcp_enable_from_usb: bool = False
    auto_connect: bool = True
    default_ability: str = "EntryAbility"
    app_packages: Mapping[str, str] = field(default_factory=lambda: dict(DEFAULT_APP_PACKAGES))
    screen_size: tuple[int, int] | None = None
    action_delay: float = 0.5
    _installed_bundles: set[str] | None = field(default=None, init=False, repr=False)
    _last_point: tuple[int, int] | None = field(default=None, init=False, repr=False)
    _connection_strategy: HdcConnectionStrategy | None = field(default=None, init=False, repr=False)
    _connected: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        self.device_id = self.device_id or os.environ.get("HDC_DEVICE_ID")
        self.hdc_path = os.environ.get("HDC_PATH", self.hdc_path)
        self.connection_mode = os.environ.get("HDC_CONNECTION_MODE", self.connection_mode).lower()
        self.tcp_host = self.tcp_host or os.environ.get("HDC_TCP_HOST")
        self.tcp_port = int(os.environ.get("HDC_TCP_PORT", str(self.tcp_port)))
        self.tcp_enable_from_usb = self.tcp_enable_from_usb or self._env_bool("HDC_TCP_ENABLE_FROM_USB")
        self.auto_connect = self.auto_connect and not self._env_bool("HDC_DISABLE_AUTO_CONNECT")
        self.default_ability = os.environ.get("HDC_DEFAULT_ABILITY", self.default_ability)
        env_screen_size = os.environ.get("HDC_SCREEN_SIZE")
        if env_screen_size and not self.screen_size:
            self.screen_size = self.parse_screen_size(env_screen_size)
        self._connection_strategy = self._make_connection_strategy()

    @property
    def command_prefix(self) -> list[str]:
        command = [self.hdc_path]
        if self.device_id:
            command.extend(["-t", self.device_id])
        return command

    def run(self, args: Sequence[object], timeout: float = 20, check: bool = True) -> str:
        self._ensure_connected()
        return self._run_raw(args, timeout=timeout, check=check, target=True)

    def _run_raw(
        self,
        args: Sequence[object],
        timeout: float = 20,
        check: bool = True,
        target: bool = True,
    ) -> str:
        command = (self.command_prefix if target else [self.hdc_path]) + [str(arg) for arg in args]
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        if check and result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise HdcCommandError(f"HDC command failed ({result.returncode}): {' '.join(command)}\n{detail}")
        return (result.stdout or result.stderr).strip()

    def _ensure_connected(self) -> None:
        if not self.auto_connect or self._connected:
            return
        if self._connection_strategy:
            self._connection_strategy.ensure_connected(self)
        self._connected = True

    def _make_connection_strategy(self) -> HdcConnectionStrategy:
        if self.connection_mode == "usb":
            return UsbHdcConnectionStrategy()
        if self.connection_mode == "tcp":
            if not self.tcp_host:
                raise ValueError("HDC TCP mode requires tcp_host or HDC_TCP_HOST.")
            return TcpHdcConnectionStrategy(
                host=self.tcp_host,
                port=self.tcp_port,
                enable_from_usb=self.tcp_enable_from_usb,
            )
        raise ValueError(f"Unsupported HDC connection mode: {self.connection_mode}")

    @staticmethod
    def _env_bool(name: str) -> bool:
        return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}

    def shell(self, args: str | Sequence[object], timeout: float = 20, check: bool = True) -> str:
        if isinstance(args, str):
            return self.run(["shell", args], timeout=timeout, check=check)
        return self.run(["shell", *args], timeout=timeout, check=check)

    def list_targets(self) -> str:
        self._ensure_connected()
        return self._run_raw(["list", "targets"], timeout=10, target=False)

    def wait_for_device(self) -> None:
        self.run(["wait"], timeout=60)

    def switch_to_tcp(self, host: str | None = None, port: int | None = None) -> str:
        """Enable TCP HDC through the current USB target, then connect to it."""
        tcp_host = host or self.tcp_host or self.detect_device_ip()
        if not tcp_host:
            raise RuntimeError("Unable to detect OpenHarmony device IP. Pass host explicitly.")
        tcp_port = port or self.tcp_port
        strategy = TcpHdcConnectionStrategy(host=tcp_host, port=tcp_port, enable_from_usb=True)
        self._connected = False
        strategy.ensure_connected(self)
        self.connection_mode = "tcp"
        self.tcp_host = tcp_host
        self.tcp_port = tcp_port
        self._connection_strategy = TcpHdcConnectionStrategy(host=tcp_host, port=tcp_port)
        self._connected = True
        return strategy.target

    def detect_device_ip(self) -> str | None:
        probes: Iterable[Sequence[str]] = (
            ["ip", "-f", "inet", "addr", "show"],
            ["ifconfig"],
            ["ip", "addr"],
        )
        for probe in probes:
            output = self.shell(probe, timeout=10, check=False)
            for match in re.finditer(r"\b(?:inet\s+)?(\d{1,3}(?:\.\d{1,3}){3})\b", output):
                ip = match.group(1)
                if self._is_device_lan_ip(ip):
                    return ip
        return None

    @staticmethod
    def _is_device_lan_ip(ip: str) -> bool:
        if ip.startswith(("127.", "169.254.")):
            return False
        return ip.startswith(("10.", "172.", "192.168."))

    def screenshot(self, local_path: str | os.PathLike[str]) -> Path:
        """Capture the screen into a local PNG file."""
        local = Path(local_path)
        local.parent.mkdir(parents=True, exist_ok=True)
        remote = self.remote_tmp(".png")
        commands = [
            ["uitest", "screenCap", "-p", remote],
            ["screenshot", remote],
            ["snapshot_display", "-f", remote],
        ]
        last_error: Exception | None = None
        try:
            for command in commands:
                try:
                    self.shell(command, timeout=15)
                    self.run(["file", "recv", remote, str(local)], timeout=30)
                    return local
                except Exception as exc:
                    last_error = exc
            raise RuntimeError(f"Failed to capture screenshot through HDC: {last_error}")
        finally:
            self.shell(["rm", "-f", remote], check=False)

    def click(self, x: float, y: float) -> None:
        x, y = self.absolute_point(x, y)
        self._last_point = (x, y)
        self.ui_input("click", x, y)
        time.sleep(self.action_delay)

    def long_click(self, x: float, y: float) -> None:
        x, y = self.absolute_point(x, y)
        self.ui_input("longClick", x, y)
        time.sleep(self.action_delay)

    def double_click(self, x: float, y: float) -> None:
        x, y = self.absolute_point(x, y)
        self.ui_input("doubleClick", x, y)
        time.sleep(self.action_delay)

    def input_text(self, text: str) -> None:
        self._validate_input_text(text)
        x, y = self._last_point or self.default_input_point()
        self.ui_input("inputText", x, y, text)
        time.sleep(self.action_delay)

    def clear_text(self, max_chars: int = 80) -> None:
        for _ in range(max(1, min(int(max_chars), 200))):
            self.ui_input("keyEvent", KEY_ALIASES["DEL"])
            self.ui_input("keyEvent", KEY_ALIASES["FORWARD_DEL"])
        time.sleep(min(self.action_delay, 0.3))

    @staticmethod
    def _validate_input_text(text: str) -> None:
        if not text:
            return
        if not text.isascii():
            raise ValueError("OpenHarmony input_text only supports English/ASCII text with the current IME.")
        if any(char.isspace() for char in text):
            raise ValueError("OpenHarmony input_text does not support spaces reliably with the current HDC input primitive.")

    def swipe(self, direction: str, scale: float = 0.5) -> None:
        width, height = self.get_screen_size()
        cx, cy = width // 2, height // 2
        dx, dy = int(width * scale / 2), int(height * scale / 2)
        direction = direction.lower()
        if direction == "up":
            self.swipe_with_coords(cx, cy + dy, cx, cy - dy)
        elif direction == "down":
            self.swipe_with_coords(cx, cy - dy, cx, cy + dy)
        elif direction == "left":
            self.swipe_with_coords(cx + dx, cy, cx - dx, cy)
        elif direction == "right":
            self.swipe_with_coords(cx - dx, cy, cx + dx, cy)
        else:
            raise ValueError(f"Unsupported swipe direction: {direction}")

    def swipe_with_coords(self, start_x: float, start_y: float, end_x: float, end_y: float, duration_ms: int = 2000) -> None:
        start_x, start_y = self.absolute_point(start_x, start_y)
        end_x, end_y = self.absolute_point(end_x, end_y)
        self.ui_input("swipe", start_x, start_y, end_x, end_y, duration_ms)
        time.sleep(self.action_delay)

    def keyevent(self, key: str | int) -> None:
        normalized = KEY_ALIASES.get(str(key).upper(), str(key))
        self.ui_input("keyEvent", normalized)
        time.sleep(min(self.action_delay, 0.3))

    def back(self) -> None:
        self.keyevent("BACK")

    def home(self) -> None:
        self.keyevent("HOME")

    def start_app(self, app_or_bundle: str) -> None:
        bundle = self.resolve_app_bundle(app_or_bundle)
        self.app_start(bundle)

    def resolve_app_bundle(self, app_or_bundle: str) -> str:
        installed = self.list_bundles()

        if app_or_bundle in installed:
            return app_or_bundle

        mapped = self.app_packages.get(app_or_bundle)
        if mapped:
            if mapped in installed:
                return mapped
            raise RuntimeError(
                f"Mapped bundle for app '{app_or_bundle}' is not installed: {mapped}"
            )

        for candidate in APP_BUNDLE_CANDIDATES.get(app_or_bundle, []):
            if candidate in installed:
                return candidate

        keywords = [app_or_bundle.lower(), *APP_SEARCH_KEYWORDS.get(app_or_bundle, [])]
        matches = sorted(
            bundle
            for bundle in installed
            if any(keyword and keyword in bundle.lower() for keyword in keywords)
        )
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise RuntimeError(f"Ambiguous app '{app_or_bundle}'. Matching bundles: {matches}")

        raise RuntimeError(f"Unable to resolve app '{app_or_bundle}' to an installed bundle")

    def list_bundles(self, refresh: bool = False) -> set[str]:
        if self._installed_bundles is not None and not refresh:
            return self._installed_bundles

        output = self.shell(["bm", "dump", "-a"], timeout=20)
        bundles = set()
        for line in output.splitlines():
            name = line.strip()
            if "." in name and not name.startswith("{") and not name.startswith('"'):
                bundles.add(name)

        self._installed_bundles = bundles
        return bundles

    def app_start(self, bundle_name: str, ability_name: str | None = None) -> None:
        ability = ability_name or self.default_ability
        commands = [
            ["aa", "start", "-b", bundle_name, "-a", "MainAbility"],
            ["aa", "start", "-b", bundle_name, "-a", f"{bundle_name}.MainAbility"],
            ["aa", "start", "-b", bundle_name, "-a", ability],
            ["aa", "start", "-b", bundle_name],
        ]
        last_error: Exception | None = None
        for command in commands:
            try:
                output = self.shell(command, timeout=15)
                lowered = output.lower()
                if "error" in lowered or "failed" in lowered or "fail " in lowered:
                    raise HdcCommandError(output)
                time.sleep(1.5)
                return
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"Failed to start bundle '{bundle_name}': {last_error}")

    def app_stop(self, bundle_name: str) -> None:
        commands = [
            ["aa", "force-stop", bundle_name],
            ["aa", "force-stop", "-b", bundle_name],
        ]
        for command in commands:
            output = self.shell(command, timeout=10, check=False)
            if "error" not in output.lower() and "fail" not in output.lower():
                return

    def dump_hierarchy(self) -> str:
        remote = self.remote_tmp(".json")
        local = Path(os.environ.get("TMPDIR", "/tmp")) / Path(remote).name
        try:
            self.shell(["uitest", "dumpLayout", "-p", remote], timeout=15)
            self.run(["file", "recv", remote, str(local)], timeout=30)
            return local.read_text(encoding="utf-8")
        finally:
            self.shell(["rm", "-f", remote], check=False)
            local.unlink(missing_ok=True)

    def install(self, package_path: str | os.PathLike[str]) -> str:
        return self.run(["install", "-r", str(package_path)], timeout=120)

    def uninstall(self, bundle_name: str, keep_data: bool = False) -> str:
        args: list[object] = ["uninstall"]
        if keep_data:
            args.append("-k")
        args.append(bundle_name)
        return self.run(args, timeout=60)

    def ui_input(self, *args: object) -> str:
        return self.shell(["uitest", "uiInput", *args])

    def remote_tmp(self, suffix: str) -> str:
        return f"/data/local/tmp/guiagent_{os.getpid()}_{int(time.time() * 1000)}{suffix}"

    def absolute_point(self, x: float, y: float) -> tuple[int, int]:
        if 0 <= float(x) <= 1 and 0 <= float(y) <= 1:
            width, height = self.get_screen_size()
            return int(float(x) * width), int(float(y) * height)
        return int(x), int(y)

    def get_screen_size(self) -> tuple[int, int]:
        if self.screen_size:
            return self.screen_size

        probes: Iterable[Sequence[str]] = (
            ["hidumper", "-s", "RenderService", "-a", "screen"],
            ["hidumper", "-s", "WindowManagerService", "-a", "-a"],
            ["wm", "size"],
        )
        for probe in probes:
            output = self.shell(probe, timeout=10, check=False)
            parsed = self.parse_screen_size(output)
            if parsed:
                self.screen_size = parsed
                return parsed

        self.screen_size = (1080, 2340)
        return self.screen_size

    def default_input_point(self) -> tuple[int, int]:
        width, height = self.get_screen_size()
        return width // 2, max(1, height // 5)

    @staticmethod
    def parse_screen_size(text: str) -> tuple[int, int] | None:
        patterns = (
            r"(\d{3,5})\s*[xX*]\s*(\d{3,5})",
            r"width[=: ]+(\d{3,5}).*height[=: ]+(\d{3,5})",
        )
        for pattern in patterns:
            match = re.search(pattern, text, re.I | re.S)
            if match:
                return int(match.group(1)), int(match.group(2))
        return None
