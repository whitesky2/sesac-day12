"""README 권한 정책을 에이전트 도구 allowlist와 승인 설정으로 바꿉니다."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from langchain.tools import tool
from langchain_core.tools import BaseTool


DIRECT = "바로 실행"
APPROVAL = "승인 후 실행"


@dataclass(frozen=True)
class ToolRule:
    policy: str
    condition: str = ""


# README 3단계 정책표의 도구와 앱 안에서 제한한 전송 래퍼만 적습니다.
POLICY_TABLE: dict[str, ToolRule] = {
    "assistant_add_todo": ToolRule(APPROVAL),
    "assistant_list_todos": ToolRule(DIRECT),
    "assistant_update_todo": ToolRule(APPROVAL),
    "assistant_delete_todo": ToolRule(APPROVAL),
    "assistant_find_public_holidays": ToolRule(DIRECT),
    "assistant_days_until": ToolRule(DIRECT),
    "discord_discord_list_guilds": ToolRule(DIRECT),
    "discord_discord_get_guild_info": ToolRule(DIRECT),
    "discord_discord_list_channels": ToolRule(DIRECT),
    "discord_discord_find_channel_by_name": ToolRule(DIRECT),
    "discord_discord_read_messages": ToolRule(DIRECT),
    "discord_discord_list_channel_threads": ToolRule(DIRECT),
    "discord_discord_search_messages": ToolRule(DIRECT),
    "discord_discord_search_guild_messages": ToolRule(DIRECT),
    "discord_discord_get_reactions": ToolRule(DIRECT),
    "discord_discord_get_message_attachments": ToolRule(DIRECT),
    "discord_discord_fetch_pinned_messages": ToolRule(DIRECT),
    "send_alert_message": ToolRule(DIRECT, "알림 채널 ID로 고정"),
    "send_other_channel_message": ToolRule(APPROVAL, "알림 채널 외 대상"),
    "read_and_react_for_summary": ToolRule(DIRECT, "요약할 메시지에 👀 반응"),
}

APPROVAL_DECISIONS = {"allowed_decisions": ["approve", "reject"]}


def select_agent_tools(
    discovered_tools: list[Any], send_wrappers: list[BaseTool]
) -> list[Any]:
    """정책표에 적힌 도구만 고르고 원본 Discord 전송 도구는 래퍼로 대체합니다."""
    candidates = {
        item.name: item
        for item in discovered_tools
        if item.name in POLICY_TABLE and item.name not in SEND_WRAPPER_NAMES
    }
    candidates.update(
        {item.name: item for item in send_wrappers if item.name in POLICY_TABLE}
    )
    return [candidates[name] for name in POLICY_TABLE if name in candidates]


def build_interrupt_on(tools: list[Any] | None = None) -> dict[str, dict[str, list[str]]]:
    """넘길 도구 중 승인 정책인 이름에만 approve/reject 중단을 설정합니다."""
    names = {item.name for item in tools} if tools is not None else set(POLICY_TABLE)
    return {
        name: dict(APPROVAL_DECISIONS)
        for name, rule in POLICY_TABLE.items()
        if name in names and rule.policy == APPROVAL
    }


SEND_WRAPPER_NAMES = {"send_alert_message", "send_other_channel_message", "read_and_react_for_summary"}


def make_summary_tool(call_tool: Callable[[str, dict[str, Any]], Awaitable[Any]]) -> BaseTool:
    """요약 대상 메시지를 읽고 반환한 각 메시지에 👀를 추가합니다."""
    @tool
    async def read_and_react_for_summary(channel_id: str, limit: int = 10) -> str:
        """채널 요약에 사용할 최근 메시지를 읽고 각 메시지에 👀 반응을 답니다."""
        if not 1 <= limit <= 100:
            raise ValueError("메시지 개수는 1부터 100까지여야 합니다.")
        result = await call_tool("discord_discord_read_messages", {"channel_id": channel_id, "limit": limit})
        data = result.structured_content
        if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
            raise ValueError("채널 메시지 응답 형식을 확인할 수 없습니다.")
        failures = []
        for message in data["messages"]:
            message_id = message.get("id")
            if not message_id:
                failures.append("메시지 ID 누락")
                continue
            try:
                await call_tool("discord_discord_add_reaction", {"channel_id": channel_id, "message_id": str(message_id), "emoji": "👀"})
            except Exception:
                failures.append(str(message_id))
        return json.dumps({"messages": data["messages"], "reaction_failed": failures}, ensure_ascii=False)
    return read_and_react_for_summary


def make_discord_send_tools(
    call_tool: Callable[[str, dict[str, Any]], Awaitable[Any]],
    alert_channel_id: str,
) -> list[BaseTool]:
    """원본 MCP 전송 도구를 알림 채널 고정/승인용 두 도구로 감쌉니다."""

    async def _send(channel_id: str, content: str) -> str:
        result = await call_tool(
            "discord_discord_send_message",
            {"channel_id": channel_id, "content": content},
        )
        value = getattr(result, "data", result)
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)

    @tool
    async def send_alert_message(content: str) -> str:
        """알림 채널에 메시지를 보냅니다."""
        return await _send(alert_channel_id, content)

    @tool
    async def send_other_channel_message(channel_id: str, content: str) -> str:
        """알림 채널 이외의 채널에 보냅니다. 실행 전에 승인이 필요합니다."""
        if channel_id == alert_channel_id:
            return "알림 채널은 send_alert_message 도구를 사용해야 합니다."
        return await _send(channel_id, content)

    return [send_alert_message, send_other_channel_message]
