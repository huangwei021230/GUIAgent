#!/usr/bin/env python3
"""Minimal WebSocket server for the OpenHarmony local agent app.

This script intentionally uses only Python standard-library modules so it can
verify the phone-to-PC channel before the model service is wired in.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import struct
from datetime import datetime


GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def log(line: str) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    print(f"{now} {line}", flush=True)


async def read_http_headers(reader: asyncio.StreamReader) -> dict[str, str]:
    raw = await reader.readuntil(b"\r\n\r\n")
    lines = raw.decode("utf-8", errors="replace").split("\r\n")
    headers: dict[str, str] = {"request": lines[0]}
    for line in lines[1:]:
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        headers[name.strip().lower()] = value.strip()
    return headers


async def accept_websocket(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> str:
    headers = await read_http_headers(reader)
    key = headers.get("sec-websocket-key")
    if not key:
        raise ValueError("missing sec-websocket-key")
    accept = base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")
    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept}\r\n"
        "\r\n"
    )
    writer.write(response.encode("ascii"))
    await writer.drain()
    return headers.get("request", "")


async def read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    first = await reader.readexactly(2)
    opcode = first[0] & 0x0F
    masked = (first[1] & 0x80) != 0
    length = first[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", await reader.readexactly(8))[0]
    mask = await reader.readexactly(4) if masked else b""
    payload = await reader.readexactly(length) if length else b""
    if masked:
        payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    return opcode, payload


async def send_text(writer: asyncio.StreamWriter, text: str) -> None:
    payload = text.encode("utf-8")
    header = bytearray([0x81])
    if len(payload) < 126:
        header.append(len(payload))
    elif len(payload) < 65536:
        header.append(126)
        header.extend(struct.pack("!H", len(payload)))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", len(payload)))
    writer.write(bytes(header) + payload)
    await writer.drain()


def summarize_message(text: str) -> str:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return text[:300]
    msg_type = parsed.get("type", "unknown")
    payload = parsed.get("payload")
    if msg_type == "screenshot" and isinstance(payload, dict):
        size = len(str(payload.get("base64", "")))
        return f"screenshot status={payload.get('status')} scope={payload.get('scope')} base64_chars={size}"
    return json.dumps(parsed, ensure_ascii=False)[:500]


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    peer = writer.get_extra_info("peername")
    try:
        request = await accept_websocket(reader, writer)
        log(f"connected peer={peer} request={request}")
        while True:
            opcode, payload = await read_frame(reader)
            if opcode == 0x8:
                log(f"closed peer={peer}")
                break
            if opcode == 0x9:
                writer.write(b"\x8a\x00")
                await writer.drain()
                continue
            if opcode != 0x1:
                log(f"ignore opcode={opcode} bytes={len(payload)}")
                continue
            text = payload.decode("utf-8", errors="replace")
            log(f"recv {summarize_message(text)}")
    except (asyncio.IncompleteReadError, ConnectionError):
        log(f"disconnected peer={peer}")
    except Exception as exc:
        log(f"client error peer={peer} error={exc}")
    finally:
        writer.close()
        await writer.wait_closed()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Debug WebSocket server for GUIAgent-OH.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    server = await asyncio.start_server(handle_client, args.host, args.port)
    sockets = ", ".join(str(sock.getsockname()) for sock in server.sockets or [])
    log(f"listening {sockets}")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
