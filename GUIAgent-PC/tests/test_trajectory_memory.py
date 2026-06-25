import json
import tempfile
import unittest
from pathlib import Path

from guiagent.memory import TrajectoryMemoryStore, TrajectoryReplayer, task_key


class FakeDevice:
    def __init__(self):
        self.calls = []

    def click(self, x, y):
        self.calls.append(("click", x, y))

    def long_click(self, x, y):
        self.calls.append(("long_click", x, y))

    def double_click(self, x, y):
        self.calls.append(("double_click", x, y))

    def input(self, text):
        self.calls.append(("input", text))

    def clear_text(self, max_chars=80):
        self.calls.append(("clear_text", max_chars))

    def keyevent(self, key):
        self.calls.append(("keyevent", key))

    def swipe(self, direction, scale=0.5):
        self.calls.append(("swipe", direction, scale))

    def swipe_with_coords(self, start_x, start_y, end_x, end_y):
        self.calls.append(("swipe_with_coords", start_x, start_y, end_x, end_y))

    def start_app(self, app_name):
        self.calls.append(("start_app", app_name))

    def app_start(self, package_name):
        self.calls.append(("app_start", package_name))


class TrajectoryMemoryTest(unittest.TestCase):
    def test_store_saves_successful_actions_by_normalized_task_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "device_type": "Harmony",
                        "actions": [
                            {
                                "type": "open_app",
                                "action_index": 1,
                                "app_name": "browser",
                                "reasoning": "open browser",
                            },
                            {
                                "type": "input",
                                "action_index": 2,
                                "text": "openharmony.cn",
                                "reasoning": "search",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            store = TrajectoryMemoryStore(tmp_path / "memory")
            memory_path = store.save_from_actions_file("打开浏览器搜索OpenHarmony官网", actions_path, source_run_dir=tmp_path)

            self.assertEqual(memory_path, store.memory_path(" 打开浏览器搜索OpenHarmony官网 "))
            memory = store.load("打开浏览器搜索OpenHarmony官网")
            self.assertEqual(memory["task_key"], task_key("打开浏览器搜索OpenHarmony官网"))
            self.assertEqual(memory["actions"][0], {"type": "open_app", "app_name": "browser", "reasoning": "open browser"})
            self.assertEqual(memory["actions"][1]["text"], "openharmony.cn")
            self.assertTrue((tmp_path / "memory" / "index.json").exists())

    def test_store_skips_failed_or_empty_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            actions_path = Path(tmp) / "actions.json"
            actions_path.write_text(json.dumps({"status": "failed", "actions": [{"type": "click"}]}), encoding="utf-8")
            store = TrajectoryMemoryStore(Path(tmp) / "memory")
            self.assertIsNone(store.save_from_actions_file("task", actions_path, source_run_dir=tmp))

            actions_path.write_text(json.dumps({"status": "success", "actions": []}), encoding="utf-8")
            self.assertIsNone(store.save_from_actions_file("task", actions_path, source_run_dir=tmp))

    def test_store_rejects_search_memory_without_required_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [
                            {"type": "open_app", "app_name": "browser"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")

            memory_path = store.save_from_actions_file(
                "Open browser and search openharmony.cn",
                actions_path,
                source_run_dir=tmp_path,
            )

            self.assertIsNone(memory_path)
            self.assertFalse(store.memory_path("Open browser and search openharmony.cn").exists())

    def test_store_rejects_search_memory_without_clear_text_before_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [
                            {"type": "open_app", "app_name": "browser"},
                            {"type": "input_text", "text": "openharmony.cn"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")

            memory_path = store.save_from_actions_file(
                "Open browser and search openharmony.cn",
                actions_path,
                source_run_dir=tmp_path,
            )

            self.assertIsNone(memory_path)
            self.assertFalse(store.memory_path("Open browser and search openharmony.cn").exists())

    def test_store_records_replay_statistics(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [
                            {"type": "open_app", "app_name": "browser"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")
            store.save_from_actions_file("Open browser", actions_path, source_run_dir=tmp_path)

            store.record_replay_result("Open browser", success=True)
            store.record_replay_result("Open browser", success=False, error="stale UI")

            memory = store.load("Open browser")
            self.assertEqual(memory["replay_success_count"], 1)
            self.assertEqual(memory["replay_failure_count"], 1)
            self.assertEqual(memory["last_replay_error"], "stale UI")
            self.assertIn("last_replayed_at", memory)

    def test_replayer_executes_cached_actions(self):
        device = FakeDevice()
        memory = {
            "actions": [
                {"type": "open_app", "app_name": "browser"},
                {"type": "click", "coordinate": [100, 200]},
                {"type": "clear_text", "maxChars": 8},
                {"type": "input", "text": "openharmony.cn"},
                {"type": "scroll", "start_coordinate": [300, 900], "end_coordinate": [300, 200]},
                {"type": "back"},
            ]
        }

        result = TrajectoryReplayer(device, action_delay=0).replay(memory)

        self.assertEqual(result.status, "success")
        self.assertEqual(
            device.calls,
            [
                ("start_app", "browser"),
                ("click", 100, 200),
                ("clear_text", 8),
                ("input", "openharmony.cn"),
                ("keyevent", "ENTER"),
                ("swipe_with_coords", 300, 900, 300, 200),
                ("keyevent", "BACK"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
