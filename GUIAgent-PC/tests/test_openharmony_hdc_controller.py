import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from guiagent.adapters import MobiAgentDeviceAdapter
from guiagent.controllers import OpenHarmonyHdcController, TcpHdcConnectionStrategy


class FakeHdcController(OpenHarmonyHdcController):
    def __init__(self):
        super().__init__(device_id="SERIAL", hdc_path="hdc", screen_size=(1000, 2000), action_delay=0)
        self.commands = []

    def run(self, args, timeout=20, check=True):
        self.commands.append([str(arg) for arg in args])
        if len(args) >= 4 and args[:2] == ["file", "recv"]:
            Path(args[3]).write_bytes(b"data")
        return ""


class OpenHarmonyHdcControllerTest(unittest.TestCase):
    def setUp(self):
        self.controller = FakeHdcController()

    def test_click_uses_hdc_uitest_uiinput(self):
        self.controller.click(123, 456)
        self.assertEqual(self.controller.commands[-1], ["shell", "uitest", "uiInput", "click", "123", "456"])

    def test_normalized_coordinates_use_screen_size(self):
        self.controller.click(0.5, 0.25)
        self.assertEqual(self.controller.commands[-1], ["shell", "uitest", "uiInput", "click", "500", "500"])

    def test_swipe_direction_maps_to_absolute_drag(self):
        self.controller.swipe("up", scale=0.5)
        self.assertEqual(
            self.controller.commands[-1],
            ["shell", "uitest", "uiInput", "swipe", "500", "1500", "500", "500", "2000"],
        )

    def test_keyevent_maps_back(self):
        self.controller.keyevent("BACK")
        self.assertEqual(self.controller.commands[-1], ["shell", "uitest", "uiInput", "keyEvent", "Back"])

    def test_clear_text_uses_delete_and_forward_delete(self):
        self.controller.clear_text(max_chars=1)
        self.assertEqual(
            self.controller.commands[-2:],
            [
                ["shell", "uitest", "uiInput", "keyEvent", "2055"],
                ["shell", "uitest", "uiInput", "keyEvent", "2071"],
            ],
        )

    def test_screenshot_falls_through_hdc_file_recv(self):
        target = Path(__file__).with_suffix(".png")
        try:
            self.controller.screenshot(target)
            self.assertTrue(target.exists())
            self.assertIn(["file", "recv"], [command[:2] for command in self.controller.commands])
        finally:
            target.unlink(missing_ok=True)

    def test_mobiagent_adapter_exposes_runner_names(self):
        adapter = MobiAgentDeviceAdapter(controller=self.controller)
        adapter.input("hello")
        self.assertEqual(self.controller.commands[-1], ["shell", "uitest", "uiInput", "inputText", "500", "400", "hello"])

    def test_input_uses_last_clicked_point(self):
        self.controller.click(123, 456)
        self.controller.input_text("hello")
        self.assertEqual(self.controller.commands[-1], ["shell", "uitest", "uiInput", "inputText", "123", "456", "hello"])

    def test_input_rejects_non_ascii_text(self):
        with self.assertRaisesRegex(ValueError, "English/ASCII"):
            self.controller.input_text("中文")

    def test_input_rejects_spaces(self):
        with self.assertRaisesRegex(ValueError, "spaces"):
            self.controller.input_text("open harmony")

    def test_resolve_app_bundle_uses_installed_mapping(self):
        self.controller._installed_bundles = {"com.ohos.settings"}
        self.assertEqual(self.controller.resolve_app_bundle("settings"), "com.ohos.settings")

    def test_resolve_app_bundle_rejects_uninstalled_mapping(self):
        self.controller._installed_bundles = {"com.ohos.settings"}
        with self.assertRaisesRegex(RuntimeError, "not installed"):
            self.controller.resolve_app_bundle("weather")

    def test_resolve_app_bundle_uses_unique_keyword_match(self):
        self.controller._installed_bundles = {"com.vendor.browser"}
        self.assertEqual(self.controller.resolve_app_bundle("browser"), "com.vendor.browser")

    def test_resolve_app_bundle_reports_missing_browser(self):
        self.controller._installed_bundles = {"com.ohos.settings", "com.ohos.arkwebcore"}
        with self.assertRaisesRegex(RuntimeError, "Unable to resolve app 'browser'"):
            self.controller.resolve_app_bundle("browser")

    def test_mobiagent_adapter_normalizes_jpeg_screenshot(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")

        class PngFakeController(FakeHdcController):
            def screenshot(self, local_path):
                image = Image.new("RGBA", (4, 4), (255, 0, 0, 255))
                image.save(local_path, format="PNG")
                return Path(local_path)

        target = Path(__file__).with_suffix(".jpg")
        try:
            adapter = MobiAgentDeviceAdapter(controller=PngFakeController())
            adapter.screenshot(str(target))
            with Image.open(target) as image:
                self.assertEqual(image.mode, "RGB")
                self.assertEqual(image.format, "JPEG")
        finally:
            target.unlink(missing_ok=True)

    def test_list_targets_does_not_scope_to_target(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(returncode=0, stdout="SERIAL\n", stderr="")

        controller = OpenHarmonyHdcController(device_id="SERIAL", hdc_path="hdc", auto_connect=False)
        with patch("guiagent.controllers.openharmony_hdc.subprocess.run", side_effect=fake_run):
            self.assertEqual(controller.list_targets(), "SERIAL")

        self.assertEqual(calls[-1], ["hdc", "list", "targets"])

    def test_tcp_strategy_connects_without_target_then_sets_target(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(returncode=0, stdout="connected", stderr="")

        controller = OpenHarmonyHdcController(
            hdc_path="hdc",
            connection_mode="tcp",
            tcp_host="192.168.60.50",
            tcp_port=8710,
        )
        with patch("guiagent.controllers.openharmony_hdc.subprocess.run", side_effect=fake_run):
            controller.shell(["echo", "ok"])

        self.assertEqual(calls[0], ["hdc", "tconn", "192.168.60.50:8710"])
        self.assertEqual(calls[1], ["hdc", "-t", "192.168.60.50:8710", "shell", "echo", "ok"])

    def test_tcp_strategy_can_enable_tmode_from_usb_first(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(returncode=0, stdout="ok", stderr="")

        controller = OpenHarmonyHdcController(device_id="USB123", hdc_path="hdc", auto_connect=False)
        strategy = TcpHdcConnectionStrategy(host="192.168.60.50", port=8710, enable_from_usb=True)
        with patch("guiagent.controllers.openharmony_hdc.subprocess.run", side_effect=fake_run):
            with patch("guiagent.controllers.openharmony_hdc.time.sleep"):
                strategy.ensure_connected(controller)

        self.assertEqual(calls[0], ["hdc", "-t", "USB123", "tmode", "port", "8710"])
        self.assertEqual(calls[1], ["hdc", "tconn", "192.168.60.50:8710"])
        self.assertEqual(controller.device_id, "192.168.60.50:8710")


if __name__ == "__main__":
    unittest.main()
