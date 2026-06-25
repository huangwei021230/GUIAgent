"""MobiAgent runner adapter for the OpenHarmony HDC controller."""

from __future__ import annotations

from guiagent.controllers import OpenHarmonyHdcController


class MobiAgentDeviceAdapter:
    """Expose MobiAgent's device method names without modifying MobiAgent."""

    def __init__(self, controller: OpenHarmonyHdcController | None = None, **controller_kwargs):
        self.controller = controller or OpenHarmonyHdcController(**controller_kwargs)
        self.app_package_names = dict(self.controller.app_packages)

    def start_app(self, app: str) -> None:
        self.controller.start_app(app)

    def app_start(self, package_name: str) -> None:
        self.controller.app_start(package_name)

    def app_stop(self, package_name: str) -> None:
        self.controller.app_stop(package_name)

    def screenshot(self, path: str) -> None:
        output_path = self.controller.screenshot(path)
        if str(path).lower().endswith((".jpg", ".jpeg")):
            from PIL import Image

            with Image.open(output_path) as image:
                image.convert("RGB").save(output_path, format="JPEG")

    def click(self, x, y) -> None:
        self.controller.click(x, y)

    def long_click(self, x, y) -> None:
        self.controller.long_click(x, y)

    def double_click(self, x, y) -> None:
        self.controller.double_click(x, y)

    def input(self, text: str) -> None:
        self.controller.input_text(text)

    def clear_text(self, max_chars: int = 80) -> None:
        self.controller.clear_text(max_chars=max_chars)

    def swipe(self, direction: str, scale: float = 0.5) -> None:
        self.controller.swipe(direction, scale)

    def swipe_with_coords(self, start_x, start_y, end_x, end_y) -> None:
        self.controller.swipe_with_coords(start_x, start_y, end_x, end_y)

    def keyevent(self, key) -> None:
        self.controller.keyevent(key)

    def dump_hierarchy(self) -> str:
        return self.controller.dump_hierarchy()

    def install(self, package_path: str) -> str:
        return self.controller.install(package_path)

    def uninstall(self, package_name: str, keep_data: bool = False) -> str:
        return self.controller.uninstall(package_name, keep_data=keep_data)
