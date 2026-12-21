"""두 MCP 서버의 도구를 나열하고 Discord 읽기 도구를 확인합니다."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Iterator

from dotenv import dotenv_values
from fastmcp import Client
from fastmcp.client.group import ClientGroup
from fastmcp.client.transports import StdioTransport


FOLDER = Path(__file__).resolve().parents[1]
ROOT = FOLDER.parents[2]
MCP_CONFIG_PATH = FOLDER / "mcp.json"
GUILD_ID = "1584468033903005736"


def _base_environment() -> dict[str, str]:
    """stdio 서버 실행에 필요한 비밀 아닌 기본 환경만 전달합니다."""
    keys = ("PATH", "HOME", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "WINDIR")
    return {key: os.environ[key] for key in keys if key in os.environ}


def _make_client(server_config: dict[str, Any], extra_env: dict[str, str] | None = None) -> Client:
    env = _base_environment()
    env.update({str(key): str(value) for key, value in server_config.get("env", {}).items()})
    if extra_env:
        env.update(extra_env)

    transport = StdioTransport(
        command=server_config["command"],
        args=server_config.get("args", []),
        env=env,
        cwd=str(ROOT),
    )
    return Client(transport)


def _annotation_hint(tool: Any, camel_name: str, snake_name: str) -> bool | None:
    annotations = getattr(tool, "annotations", None)
    if isinstance(annotations, dict):
        return annotations.get(camel_name, annotations.get(snake_name))
    if annotations is None:
        return None
    return getattr(annotations, snake_name, None)


def _shown(value: bool | None) -> str:
    return "미표시" if value is None else str(value)


def _walk_channel_records(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return
        yield from _walk_channel_records(parsed)
        return

    if isinstance(value, list):
        for item in value:
            yield from _walk_channel_records(item)
        return

    if isinstance(value, dict):
        channel_id = value.get("id", value.get("channelId"))
        name = value.get("name")
        if channel_id is not None and isinstance(name, str):
            yield value
        for item in value.values():
            if isinstance(item, (dict, list)):
                yield from _walk_channel_records(item)


def _result_payload(result: Any) -> Any:
    """FastMCP의 구조화 데이터 또는 JSON 텍스트 응답을 꺼냅니다."""
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured

    data = getattr(result, "data", None)
    if data is not None:
        return data

    content = getattr(result, "content", [])
    text_blocks = [getattr(block, "text", "") for block in content]
    return [block for block in text_blocks if block]


def _is_text_channel(channel: dict[str, Any]) -> bool:
    channel_type = channel.get("type", channel.get("channelType"))
    if channel_type is None:
        return True
    return channel_type in (0, "0", "text", "GUILD_TEXT", "GuildText")


def _channel_id(channel: dict[str, Any]) -> str:
    return str(channel.get("id", channel.get("channelId")))


async def main() -> None:
    config = json.loads(MCP_CONFIG_PATH.read_text(encoding="utf-8"))
    servers = config["mcpServers"]
    discord_config = servers["discord"]
    discord_config_env = discord_config.get("env", {})
    if "DISCORD_TOKEN" in discord_config_env:
        raise RuntimeError("mcp.json 에 DISCORD_TOKEN 을 직접 적지 말아 주세요.")

    env_values = dotenv_values(ROOT / ".env")
    discord_token = env_values.get("DISCORD_TOKEN")
    if not discord_token:
        raise RuntimeError("저장소 맨 위 .env 에 DISCORD_TOKEN 을 설정해 주세요.")

    group = ClientGroup(
        {
            "assistant": _make_client(servers["assistant"]),
            "discord": _make_client(
                discord_config,
                extra_env={"DISCORD_TOKEN": discord_token},
            ),
        }
    )

    async with group:
        tools = await group.list_tools()
        print("| 도구 이름 | 읽기 전용(readOnlyHint) | 파괴적(destructiveHint) |")
        print("|---|---:|---:|")
        for tool in tools:
            read_only = _annotation_hint(tool, "readOnlyHint", "read_only_hint")
            destructive = _annotation_hint(tool, "destructiveHint", "destructive_hint")
            print(f"| {tool.name} | {_shown(read_only)} | {_shown(destructive)} |")

        channels_result = await group.call_tool(
            "discord_discord_list_channels",
            {"guild_id": GUILD_ID},
        )
        channels = list(_walk_channel_records(_result_payload(channels_result)))
        text_channels = [channel for channel in channels if _is_text_channel(channel)]
        unique_text_channels = {
            _channel_id(channel): channel for channel in text_channels
        }
        print("텍스트 채널 이름과 ID:")
        for channel_id, channel in unique_text_channels.items():
            print(f"- #{channel['name']}: {channel_id}")

        study_channel = next(
            (
                channel
                for channel in unique_text_channels.values()
                if channel["name"].removeprefix("#") == "공부"
            ),
            None,
        )
        if study_channel is None:
            raise RuntimeError("연습 서버에서 텍스트 채널 '공부'를 찾지 못했습니다.")

        study_channel_id = _channel_id(study_channel)
        messages_result = await group.call_tool(
            "discord_discord_read_messages",
            {"channel_id": study_channel_id, "limit": 10},
        )
        print(f"공부 채널 메시지 10개 (#{study_channel['name']}, {study_channel_id}):")
        print(_result_payload(messages_result))


if __name__ == "__main__":
    asyncio.run(main())
