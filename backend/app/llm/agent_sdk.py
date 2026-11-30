"""Claude Agent SDK runner.

The Coach and Story agents run through the Claude Agent SDK so they can load the
project's Agent Skills (`.claude/skills/*/SKILL.md`) and call Lumina's
deterministic safety tools exposed as an in-process MCP server. Numbers that
matter for safety (calories, loss rate, timelines) are always computed by our
own code; the agent only explains and personalises them.

Fallback chain: Agent SDK -> Messages API (app.llm.claude) -> deterministic templates.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.config import get_settings
from app.core.consent import cloud_ok
from app.llm.claude import extract_json

log = logging.getLogger("lumina.agent_sdk")


async def _run(prompt: str, system: str, skills: list[str], tools: list | None) -> str:
    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeAgentOptions,
        TextBlock,
        create_sdk_mcp_server,
        query,
    )

    s = get_settings()
    mcp_servers: dict[str, Any] = {}
    allowed = ["Skill"]
    if tools:
        mcp_servers["lumina"] = create_sdk_mcp_server(name="lumina", version="1.0.0", tools=tools)
        allowed += [f"mcp__lumina__{t.name}" for t in tools]
    opts = ClaudeAgentOptions(
        system_prompt=system,
        model=s.claude_model,
        cwd=str(s.project_root),
        setting_sources=["project"],      # loads .claude/skills from the repo
        skills=skills or None,
        allowed_tools=allowed,
        disallowed_tools=["Bash", "Write", "Edit", "WebFetch", "WebSearch"],  # least privilege
        mcp_servers=mcp_servers,
        max_turns=8,
        permission_mode="dontAsk",
        env={"ANTHROPIC_API_KEY": s.anthropic_api_key or ""},
    )
    chunks: list[str] = []
    async for message in query(prompt=prompt, options=opts):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    chunks.append(block.text)
    return "\n".join(chunks)


def run_skill_agent_json(prompt: str, system: str, skills: list[str], tools: list | None = None) -> Any | None:
    s = get_settings()
    if not (s.has_claude and s.use_agent_sdk and cloud_ok()):
        return None
    try:
        text = asyncio.run(asyncio.wait_for(_run(prompt, system, skills, tools), timeout=90))
        return extract_json(text)
    except Exception as exc:
        log.warning("agent sdk run failed, falling back: %s", exc)
        return None
