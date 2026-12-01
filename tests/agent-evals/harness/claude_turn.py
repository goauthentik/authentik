"""Run one Claude Code turn through the Agent SDK, so AskUserQuestion works headless.

Started by agents.ClaudeCode in its own environment
(`uv run --no-project --with claude-agent-sdk==<pin>`), so the SDK never becomes a
dependency of the authentik project. Standalone: no imports from the harness.

Protocol, one JSON object per line:
  stdin, first line: the turn config (prompt, cwd, model, resume, allowed_tools,
    settings, cli_path, env).
  stdout: {"event": {...}} for each message, shaped like `claude -p --output-format
    stream-json` events so the graders read both the same way;
    {"ask": {...AskUserQuestion input...}} when the agent asks the admin something.
  stdin, after each ask: {"answers": {question: label}} or {"deny": "reason"}.
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    query,
)

# Same wording as headless `claude -p` uses, so agents meet the same refusal either way.
DENIED = (
    "Permission for this tool use was denied. It requires approval, and this session has no "
    "approval surface, so it was denied automatically."
)


def emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, default=str) + "\n")
    sys.stdout.flush()


def block(b: Any) -> dict[str, Any] | None:
    if isinstance(b, TextBlock):
        return {"type": "text", "text": b.text}
    if isinstance(b, ToolUseBlock):
        return {"type": "tool_use", "id": b.id, "name": b.name, "input": b.input}
    if isinstance(b, ToolResultBlock):
        return {
            "type": "tool_result",
            "tool_use_id": b.tool_use_id,
            "content": b.content,
            "is_error": b.is_error,
        }
    return None  # thinking blocks are not needed for grading


def event(m: Any) -> dict[str, Any] | None:
    if isinstance(m, SystemMessage):
        return {"type": "system", "subtype": m.subtype, **m.data}
    if isinstance(m, AssistantMessage):
        content = [b for b in map(block, m.content) if b]
        return {"type": "assistant", "session_id": m.session_id, "message": {"content": content}}
    if isinstance(m, UserMessage):
        content = (
            m.content if isinstance(m.content, str) else [b for b in map(block, m.content) if b]
        )
        return {"type": "user", "message": {"content": content}}
    if isinstance(m, ResultMessage):
        return {
            "type": "result",
            "subtype": m.subtype,
            "is_error": m.is_error,
            "result": m.result,
            "session_id": m.session_id,
            "total_cost_usd": m.total_cost_usd,
            "usage": m.usage,
            "permission_denials": m.permission_denials,
            "num_turns": m.num_turns,
        }
    return None


async def can_use_tool(name: str, data: dict[str, Any], _ctx: Any) -> Any:
    if name != "AskUserQuestion":
        return PermissionResultDeny(message=DENIED)
    emit({"ask": data})
    reply = json.loads(await asyncio.to_thread(sys.stdin.readline) or "{}")
    if "answers" not in reply:
        return PermissionResultDeny(message=reply.get("deny") or "The admin did not answer.")
    return PermissionResultAllow(updated_input={**data, "answers": reply["answers"]})


async def main() -> None:
    config = json.loads(sys.stdin.readline())

    async def prompt() -> AsyncIterator[dict[str, Any]]:
        # can_use_tool needs streaming input.
        yield {"type": "user", "message": {"role": "user", "content": config["prompt"]}}

    options = ClaudeAgentOptions(
        model=config.get("model"),
        cwd=config["cwd"],
        resume=config.get("resume"),
        allowed_tools=config["allowed_tools"],
        settings=config["settings"],
        setting_sources=["project"],
        strict_mcp_config=True,
        cli_path=config.get("cli_path"),
        env=config.get("env") or {},
        can_use_tool=can_use_tool,
    )
    async for message in query(prompt=prompt(), options=options):
        ev = event(message)
        if ev:
            emit({"event": ev})


if __name__ == "__main__":
    asyncio.run(main())
