#!/usr/bin/env python3
"""Switch an OpenHarmony HDC USB target to TCP mode."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guiagent.controllers import OpenHarmonyHdcController


def main() -> int:
    parser = argparse.ArgumentParser(description="Enable HDC TCP mode on a USB-connected OpenHarmony device.")
    parser.add_argument("--device-id", default=None, help="USB HDC target id. Defaults to HDC_DEVICE_ID or the first target.")
    parser.add_argument("--hdc-path", default="hdc", help="Path to hdc executable.")
    parser.add_argument("--host", default=None, help="Device IP. If omitted, probe it through USB before switching.")
    parser.add_argument("--port", type=int, default=8710, help="TCP port passed to `hdc tmode port`.")
    args = parser.parse_args()

    controller = OpenHarmonyHdcController(
        device_id=args.device_id,
        hdc_path=args.hdc_path,
        connection_mode="usb",
        tcp_port=args.port,
    )
    host = args.host or controller.detect_device_ip()
    if not host:
        raise SystemExit("Unable to detect device IP through USB. Pass --host explicitly.")

    target = controller.switch_to_tcp(host=host, port=args.port)
    print(f"connected: {target}")
    print(controller.list_targets())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
