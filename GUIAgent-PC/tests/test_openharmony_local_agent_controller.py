import asyncio
import base64
import tempfile
import threading
import unittest
from pathlib import Path

from guiagent.controllers import OpenHarmonyLocalAgentController


class LocalAgentControllerTest(unittest.TestCase):
    def setUp(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.sent = []
        self.controller = OpenHarmonyLocalAgentController(command_timeout=2, action_delay=0)

        async def sender(command):
            self.sent.append(command)
            self.controller.handle_result(
                {
                    "id": command["id"],
                    "payload": {
                        "ok": True,
                        "action": command["action"],
                        "message": "ok",
                        "data": self.result_data(command),
                    },
                }
            )

        self.controller.attach(self.loop, sender)

    def tearDown(self):
        self.controller.detach()
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=2)
        self.loop.close()

    def result_data(self, command):
        if command["action"] == "screenshot":
            return {
                "base64": base64.b64encode(b"jpg").decode("ascii"),
                "width": 720,
                "height": 1280,
            }
        return {}

    def test_click_sends_websocket_command(self):
        self.controller.click(123, 456)
        self.assertEqual(self.sent[-1]["action"], "click")
        self.assertEqual(self.sent[-1]["params"], {"x": 123, "y": 456})

    def test_long_click_sends_websocket_command(self):
        self.controller.long_click(123, 456)
        self.assertEqual(self.sent[-1]["action"], "long_click")
        self.assertEqual(self.sent[-1]["params"], {"x": 123, "y": 456, "durationMs": 700})

    def test_keyevent_enter_sends_keyevent_command(self):
        self.controller.keyevent("ENTER")
        self.assertEqual(self.sent[-1]["action"], "keyevent")
        self.assertEqual(self.sent[-1]["params"], {"key": "ENTER", "keyCode": 2054})

    def test_keyevent_delete_sends_keyevent_command(self):
        self.controller.keyevent("BACKSPACE")
        self.assertEqual(self.sent[-1]["action"], "keyevent")
        self.assertEqual(self.sent[-1]["params"], {"key": "BACKSPACE", "keyCode": 2055})

        self.controller.keyevent("FORWARD_DEL")
        self.assertEqual(self.sent[-1]["action"], "keyevent")
        self.assertEqual(self.sent[-1]["params"], {"key": "FORWARD_DEL", "keyCode": 2071})

    def test_browser_start_uses_installed_openharmony_bundle_and_ability(self):
        self.controller.start_app("browser")
        self.assertEqual(self.sent[-1]["action"], "start_app")
        self.assertEqual(
            self.sent[-1]["params"],
            {"bundleName": "org.ohos.browser.cm", "abilityName": "MainAbility"},
        )

    def test_settings_start_uses_openharmony_settings_main_ability(self):
        self.controller.start_app("settings")
        self.assertEqual(self.sent[-1]["action"], "start_app")
        self.assertEqual(
            self.sent[-1]["params"],
            {"bundleName": "com.ohos.settings", "abilityName": "com.ohos.settings.MainAbility"},
        )

    def test_input_uses_last_clicked_point(self):
        self.controller.click(10, 20)
        self.controller.input_text("openharmony.cn")
        self.assertEqual(self.sent[-1]["action"], "input")
        self.assertEqual(self.sent[-1]["params"], {"text": "openharmony.cn", "x": 10, "y": 20})

    def test_clear_text_uses_last_clicked_point(self):
        self.controller.click(10, 20)
        self.controller.clear_text(max_chars=12)
        self.assertEqual(self.sent[-1]["action"], "clear_text")
        self.assertEqual(self.sent[-1]["params"], {"maxChars": 12, "x": 10, "y": 20})

    def test_clear_text_falls_back_to_delete_keyevents_for_older_agent(self):
        self.controller.detach()
        self.sent = []

        async def sender(command):
            self.sent.append(command)
            if command["action"] == "clear_text":
                payload = {
                    "ok": False,
                    "action": command["action"],
                    "message": "unsupported action: clear_text",
                    "data": {},
                }
            else:
                payload = {
                    "ok": True,
                    "action": command["action"],
                    "message": "ok",
                    "data": {},
                }
            self.controller.handle_result({"id": command["id"], "payload": payload})

        self.controller.attach(self.loop, sender)
        self.controller.click(10, 20)
        self.controller.clear_text(max_chars=1)

        self.assertEqual([command["action"] for command in self.sent[-4:]], ["clear_text", "click", "keyevent", "keyevent"])
        self.assertEqual(self.sent[-2]["params"], {"key": "DEL", "keyCode": 2055})
        self.assertEqual(self.sent[-1]["params"], {"key": "FORWARD_DEL", "keyCode": 2071})

    def test_screenshot_writes_image_and_updates_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "screen.jpg"
            self.controller.screenshot(target)
            self.assertEqual(target.read_bytes(), b"jpg")
            self.assertEqual(self.controller.get_screen_size(), (720, 1280))

    def test_rejects_non_ascii_input(self):
        with self.assertRaisesRegex(ValueError, "English/ASCII"):
            self.controller.input_text("中文")

    def test_install_uninstall_are_not_local_agent_operations(self):
        self.assertFalse(hasattr(self.controller, "install"))
        self.assertFalse(hasattr(self.controller, "uninstall"))


if __name__ == "__main__":
    unittest.main()
