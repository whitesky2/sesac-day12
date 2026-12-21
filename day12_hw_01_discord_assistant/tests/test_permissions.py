"""정책 allowlist와 Discord 채널별 승인 중단을 모델/API 없이 확인합니다."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.messages import AIMessage, HumanMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langgraph.checkpoint.memory import InMemorySaver

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from permission_policy import (
    DIRECT,
    POLICY_TABLE,
    build_interrupt_on,
    make_discord_send_tools,
    make_summary_tool,
    select_agent_tools,
)


ALERT_CHANNEL_ID = "test-alert-channel"
OTHER_CHANNEL_ID = "test-study-channel"


class FakeToolCallingModel(GenericFakeChatModel):
    """반환 메시지를 순서대로 내고 create_agent의 tool binding을 그대로 받습니다."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeToolCallingModel:
        return self


def _fake_mcp_tools() -> list[SimpleNamespace]:
    return [
        SimpleNamespace(name=name)
        for name in POLICY_TABLE
        if name not in {"send_alert_message", "send_other_channel_message"}
    ] + [
        SimpleNamespace(name="discord_discord_send_message"),
        SimpleNamespace(name="discord_discord_delete_message"),
    ]


def _tool_call(name: str, args: dict[str, str], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id}],
    )


async def _check_send_route(
    tool: Any, interrupt_on: dict[str, Any], call_id: str, args: dict[str, str]
) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    sent: list[tuple[str, dict[str, Any]]] = []

    async def fake_call_tool(name: str, payload: dict[str, Any]) -> str:
        sent.append((name, payload))
        return "모의 전송 완료"

    send_tools = make_discord_send_tools(fake_call_tool, ALERT_CHANNEL_ID)
    chosen_tool = next(item for item in send_tools if item.name == tool)
    responses = [_tool_call(tool, args, call_id)]
    if tool == "send_alert_message":
        responses.append(AIMessage(content="알림 전송 경로 확인 완료"))

    agent = create_agent(
        model=FakeToolCallingModel(messages=iter(responses)),
        tools=[chosen_tool],
        middleware=[HumanInTheLoopMiddleware(interrupt_on=interrupt_on)],
        checkpointer=InMemorySaver(),
    )
    result = await agent.ainvoke(
        {"messages": [HumanMessage(content="모의 전송 경로 확인")]},
        config={"configurable": {"thread_id": call_id}},
    )
    return result, sent


async def main() -> None:
    async def fake_call_tool(name: str, payload: dict[str, Any]) -> str:
        return "모의 전송 완료"

    send_wrappers = make_discord_send_tools(fake_call_tool, ALERT_CHANNEL_ID)
    send_wrappers.append(make_summary_tool(fake_call_tool))
    allowed_tools = select_agent_tools(_fake_mcp_tools(), send_wrappers)
    interrupt_on = build_interrupt_on(allowed_tools)

    direct_names = [
        name for name in POLICY_TABLE
        if POLICY_TABLE[name].policy == DIRECT
    ]
    approval_names = list(interrupt_on)
    print("바로 실행 도구:")
    for name in direct_names:
        print(f"- {name}")
    print("승인 대상 도구(interrupt_on):")
    for name in approval_names:
        print(f"- {name}")
    allowed_names = {item.name for item in allowed_tools}
    assert "discord_discord_send_message" not in allowed_names
    assert "discord_discord_delete_message" not in allowed_names
    assert "assistant_delete_todo" in interrupt_on
    assert "send_other_channel_message" in interrupt_on
    print("정책표 밖이라 제외:")
    print("- discord_discord_send_message (원본 전송 도구; 래퍼로 대체)")
    print("- discord_discord_delete_message")

    alert_result, alert_sent = await _check_send_route(
        "send_alert_message",
        interrupt_on,
        "alert-route",
        {"content": "테스트용 알림"},
    )
    alert_interrupted = bool(alert_result.get("__interrupt__"))
    assert not alert_interrupted
    assert len(alert_sent) == 1
    assert alert_sent[0][1]["channel_id"] == ALERT_CHANNEL_ID
    print("알림 채널 전송: 바로 실행, interrupt 없음 (모의 도구 호출)")

    other_result, other_sent = await _check_send_route(
        "send_other_channel_message",
        interrupt_on,
        "other-route",
        {"channel_id": OTHER_CHANNEL_ID, "content": "테스트용 메시지"},
    )
    other_interrupted = bool(other_result.get("__interrupt__"))
    assert other_interrupted
    assert not other_sent
    print("다른 채널 전송: 승인 interrupt 발생, 전송 도구 미호출")

    print(f"정책 도구 {len(allowed_tools)}개, 승인 도구 {len(interrupt_on)}개")


if __name__ == "__main__":
    asyncio.run(main())
