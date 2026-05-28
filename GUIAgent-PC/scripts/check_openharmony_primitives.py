#!/usr/bin/env python3
"""Smoke-test OpenHarmony HDC control primitives on a connected device."""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guiagent.controllers import OpenHarmonyHdcController


def main() -> None:
    parser = argparse.ArgumentParser(description="Check OpenHarmony HDC GUI-Agent primitives.")
    parser.add_argument("--device-id", default=None, help="HDC target id. Defaults to HDC_DEVICE_ID or the first target.")
    parser.add_argument("--hdc-path", default="hdc", help="Path to hdc executable.")
    parser.add_argument("--connection-mode", choices=["usb", "tcp"], default="usb", help="Use USB HDC or connect through HDC TCP.")
    parser.add_argument("--tcp-host", default=None, help="OpenHarmony device IP for --connection-mode tcp.")
    parser.add_argument("--tcp-port", type=int, default=8710, help="OpenHarmony HDC TCP port.")
    parser.add_argument(
        "--tcp-enable-from-usb",
        action="store_true",
        help="Before TCP connect, use the current USB target to run `hdc tmode port`.",
    )
    parser.add_argument("--screenshot", default=None, help="Where to save the screenshot PNG.")
    parser.add_argument("--tap", nargs=2, type=float, metavar=("X", "Y"), help="Optional tap point to test.")
    parser.add_argument("--input", default=None, help="Optional text to input into the focused field.")
    parser.add_argument("--swipe", choices=["up", "down", "left", "right"], default=None, help="Optional swipe direction.")
    parser.add_argument("--back", action="store_true", help="Send Back after other actions.")
    args = parser.parse_args()

    controller = OpenHarmonyHdcController(
        device_id=args.device_id,
        hdc_path=args.hdc_path,
        connection_mode=args.connection_mode,
        tcp_host=args.tcp_host,
        tcp_port=args.tcp_port,
        tcp_enable_from_usb=args.tcp_enable_from_usb,
    )
    print(controller.list_targets())

    screenshot_path = Path(args.screenshot) if args.screenshot else Path(tempfile.gettempdir()) / "guiagent_openharmony_screen.png"
    controller.screenshot(screenshot_path)
    print(f"screenshot: {screenshot_path}")

    if args.tap:
        controller.click(args.tap[0], args.tap[1])
        print(f"tap: {args.tap[0]}, {args.tap[1]}")

    if args.input is not None:
        controller.input_text(args.input)
        print("input: ok")

    if args.swipe:
        controller.swipe(args.swipe)
        print(f"swipe: {args.swipe}")

    if args.back:
        controller.back()
        print("back: ok")

    time.sleep(0.2)


if __name__ == "__main__":
    main()
