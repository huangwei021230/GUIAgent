"""Protocol models shared by the FastAPI server and OpenHarmony local agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

AgentAction = Literal[
    "screenshot",
    "click",
    "long_click",
    "swipe",
    "input",
    "clear_text",
    "back",
    "home",
    "keyevent",
    "start_app",
    "wait",
    "ping",
]


@dataclass
class AgentCommand:
    action: AgentAction
    params: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: f"cmd-{uuid4().hex[:12]}")

    def to_wire(self) -> dict[str, Any]:
        return {
            "type": "command",
            "id": self.id,
            "action": self.action,
            "params": self.params,
        }


@dataclass
class Screenshot:
    status: str
    scope: str
    mime: str
    base64: str
    width: int | None = None
    height: int | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "Screenshot":
        return cls(
            status=str(payload.get("status", "error")),
            scope=str(payload.get("scope", "global_ui")),
            mime=str(payload.get("mime", "image/jpeg")),
            base64=str(payload.get("base64", "")),
            width=payload.get("width") if isinstance(payload.get("width"), int) else None,
            height=payload.get("height") if isinstance(payload.get("height"), int) else None,
        )


def fallback_command(reason: str) -> AgentCommand:
    return AgentCommand(action="wait", params={"milliseconds": 1000, "reason": reason})
