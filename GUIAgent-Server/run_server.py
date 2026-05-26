#!/usr/bin/env python3
"""Run the GUIAgent OpenHarmony local-agent server."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="FastAPI server for GUIAgent-OH local agent.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    server_root = Path(__file__).resolve().parent
    sys.path.insert(0, str(server_root))
    uvicorn.run(
        "guiagent_server.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
