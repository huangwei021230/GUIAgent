import unittest
from pathlib import Path

from guiagent.adapters import MobiAgentDeviceAdapter
from guiagent.controllers import OpenHarmonyHdcController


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


if __name__ == "__main__":
    unittest.main()
