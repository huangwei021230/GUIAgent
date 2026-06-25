import json
import tempfile
import unittest
from pathlib import Path

from guiagent.memory import GroundingDecision, TrajectoryMemoryStore, TrajectoryReplayer, task_key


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


class FakeGrounder:
    def __init__(self, point=(9, 10)):
        self.point = point
        self.calls = []

    def ground(self, action, screenshot_path=None):
        self.calls.append((action, screenshot_path))
        return self.point


class FakeSkipGrounder:
    def __init__(self):
        self.calls = []

    def ground(self, action, screenshot_path=None):
        self.calls.append((action, screenshot_path))
        return GroundingDecision(skip=True, reason="already on target screen")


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
            self.assertIn("embedding", memory)
            self.assertIn("keywords", memory)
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

    def test_store_rejects_wlan_memory_without_navigation_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [
                            {"type": "open_app", "app_name": "settings"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")

            memory_path = store.save_from_actions_file(
                "Open settings, enter WLAN page, and report current WLAN status",
                actions_path,
                source_run_dir=tmp_path,
            )

            self.assertIsNone(memory_path)
            self.assertFalse(
                store.memory_path("Open settings, enter WLAN page, and report current WLAN status").exists()
            )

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

    def test_store_finds_fuzzy_match_with_embedding_and_reranker(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [
                            {"type": "open_app", "app_name": "browser"},
                            {"type": "click", "coordinate": [580, 80], "reasoning": "focus address bar"},
                            {"type": "clear_text"},
                            {"type": "input", "text": "openharmony.cn"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")
            store.save_from_actions_file("Open browser and search openharmony.cn", actions_path, source_run_dir=tmp_path)

            match = store.find(
                "Open browser and visit openharmony.cn",
                match_mode="fuzzy",
                embedding_threshold=0.1,
                rerank_threshold=0.1,
            )

            self.assertIsNotNone(match)
            assert match is not None
            self.assertEqual(match.match_mode, "fuzzy")
            self.assertEqual(match.matched_task, "Open browser and search openharmony.cn")
            self.assertGreater(match.score, 0)
            self.assertGreater(match.rerank_score, 0)

    def test_store_filters_fuzzy_candidates_below_rerank_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [{"type": "open_app", "app_name": "settings"}],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")
            store.save_from_actions_file("Open settings", actions_path, source_run_dir=tmp_path)

            match = store.find(
                "Open browser and search openharmony.cn",
                match_mode="fuzzy",
                embedding_threshold=0.0,
                rerank_threshold=0.95,
            )

            self.assertIsNone(match)

    def test_store_fuzzy_match_normalizes_wifi_synonym(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            actions_path = tmp_path / "actions.json"
            actions_path.write_text(
                json.dumps(
                    {
                        "status": "success",
                        "actions": [
                            {"type": "open_app", "app_name": "settings"},
                            {"type": "click", "coordinate": [360, 307], "reasoning": "open WLAN row"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            store = TrajectoryMemoryStore(tmp_path / "memory")
            store.save_from_actions_file(
                "Open settings, enter WLAN page, and report current WLAN status",
                actions_path,
                source_run_dir=tmp_path,
            )

            match = store.find("Open Settings and check Wi-Fi status", match_mode="fuzzy")

            self.assertIsNotNone(match)
            assert match is not None
            self.assertEqual(match.match_mode, "fuzzy")
            self.assertEqual(match.matched_task, "Open settings, enter WLAN page, and report current WLAN status")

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

    def test_replayer_regrounds_click_actions_for_reasoning_replay(self):
        device = FakeDevice()
        grounder = FakeGrounder(point=(9, 10))
        memory = {"actions": [{"type": "click", "coordinate": [100, 200], "reasoning": "tap search box"}]}

        result = TrajectoryReplayer(
            device,
            action_delay=0,
            replay_level="reasoning",
            grounder=grounder,
        ).replay(memory)

        self.assertEqual(result.status, "success")
        self.assertEqual(result.grounded_actions, 1)
        self.assertEqual(device.calls, [("click", 9, 10)])
        self.assertEqual(len(grounder.calls), 1)

    def test_replayer_can_skip_pointer_action_after_reasoning_grounding(self):
        device = FakeDevice()
        grounder = FakeSkipGrounder()
        memory = {"actions": [{"type": "click", "coordinate": [100, 200], "reasoning": "open WLAN row"}]}

        result = TrajectoryReplayer(
            device,
            action_delay=0,
            replay_level="reasoning",
            grounder=grounder,
        ).replay(memory)

        self.assertEqual(result.status, "success")
        self.assertEqual(result.grounded_actions, 0)
        self.assertEqual(result.skipped_actions, 1)
        self.assertEqual(device.calls, [])
        self.assertEqual(len(grounder.calls), 1)


if __name__ == "__main__":
    unittest.main()
