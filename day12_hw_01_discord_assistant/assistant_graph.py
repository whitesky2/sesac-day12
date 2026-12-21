"""Jev 분류와 두 비서 에이전트를 연결하는 그래프입니다."""
from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, TypedDict

from dotenv import dotenv_values
from fastmcp import Client
from fastmcp.client.group import ClientGroup
from fastmcp.client.transports import StdioTransport
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware, ModelCallLimitMiddleware
from langchain.mcp import MCPAdapter
from langchain_core.messages import AIMessage, HumanMessage
from langchain_typesafe import Choice, TypeSafeClassifier
from langchain_upstage import ChatUpstage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from permission_policy import build_interrupt_on, make_discord_send_tools, make_summary_tool, select_agent_tools

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parents[2]

ROUTES = {
    '일정': '할 일이나 공휴일만 다루는 요청',
    '디스코드': '디스코드 채널만 읽거나 메시지를 전송하는 요청',
    '디스코드_요약': '디스코드 채널의 메시지를 요약하는 요청',
    '일정_디스코드': '일정 또는 할 일을 먼저 조회하거나 처리한 뒤 디스코드에서 작업하는 요청',
    '디스코드_일정': '디스코드 채널을 먼저 읽은 뒤 그 결과로 할 일을 처리하는 요청',
    '일반': '도구가 필요 없는 인사나 일반 대화',
}
QUESTION = {'route': Choice(instructions='요청을 수행할 작업과 순서를 하나 고르세요. 채널 메시지를 요약하는 단독 요청은 디스코드_요약입니다. 문맥을 참조하는 요청이면 이전 대화도 참고하세요.', criteria=ROUTES)}


class State(TypedDict):
    messages: Annotated[list, add_messages]
    route: str


def create_group(env_values: dict[str, str | None]) -> ClientGroup:
    config = json.loads((FOLDER / 'mcp.json').read_text(encoding='utf-8'))['mcpServers']
    token = env_values.get('DISCORD_TOKEN')
    if not token:
        raise ValueError('저장소 맨 위 .env에 DISCORD_TOKEN이 필요합니다.')
    base = {k: os.environ[k] for k in ('PATH', 'HOME', 'TMPDIR', 'TEMP', 'TMP', 'SYSTEMROOT', 'WINDIR') if k in os.environ}
    clients = {}
    for name, server in config.items():
        environment = {**base, **server.get('env', {})}
        if name == 'discord':
            environment['DISCORD_TOKEN'] = token
        clients[name] = Client(StdioTransport(command=server['command'], args=server.get('args', []), env=environment, cwd=str(ROOT)))
    return ClientGroup(clients)


def build_graph(tools: list[Any], model: Any, classifier: Any, checkpointer: Any):
    """정책을 적용한 에이전트와 분류기를 부모 그래프에 연결합니다."""
    schedule = [t for t in tools if t.name.startswith('assistant_')]
    discord = [t for t in tools if t.name.startswith('discord_') or t.name in ('send_alert_message', 'send_other_channel_message', 'read_and_react_for_summary')]
    def agent(agent_tools, prompt):
        return create_agent(model, agent_tools, system_prompt=prompt,
            middleware=[HumanInTheLoopMiddleware(interrupt_on=build_interrupt_on(agent_tools)),
                        ModelCallLimitMiddleware(run_limit=8, exit_behavior='end')])
    schedule_agent = agent(schedule, '할 일과 공휴일 요청을 처리하세요. 할 일의 날짜가 주어지지 않으면 도구를 호출하지 말고 날짜를 물어보세요. 날짜는 YYYY-MM-DD 형식으로 전달하세요. 같은 도구 결과나 오류를 반복하지 말고 필요한 정보를 사용자에게 물어보세요. 복합 요청이면 다음 비서가 사용할 결과를 명확히 답하세요. 승인 거절 시 실행하지 않았다고 알리세요.')
    discord_agent = agent(discord, '디스코드 요청을 처리하세요. 채널 요약 요청에는 read_and_react_for_summary로 메시지를 읽고 반환된 메시지 전체를 요약하세요. reaction_failed가 비어 있지 않으면 반응을 달지 못한 메시지가 있음을 알리세요. 앞 비서의 결과를 참고하세요. 알림 채널에는 send_alert_message, 다른 채널에는 send_other_channel_message를 사용하세요. 삭제 도구는 없습니다. 승인 거절 시 실행하지 않았다고 알리세요.')
    summary_tools = [t for t in discord if t.name in ('discord_discord_list_guilds', 'discord_discord_list_channels', 'discord_discord_find_channel_by_name', 'read_and_react_for_summary')]
    summary_agent = agent(summary_tools, '요청한 텍스트 채널을 찾고 read_and_react_for_summary를 정확히 한 번 호출하세요. 개수가 없으면 최근 10개를 읽습니다. 결과에 있는 메시지만 요약하고 추가로 조회하지 마세요. reaction_failed가 있으면 반응 실패도 알리세요. 채널을 찾을 수 없으면 사용자에게 알려 주세요.')

    async def classify(state):
        history = '\n'.join(f'{m.type}: {m.content}' for m in state['messages'][-8:])
        result = await classifier.ainvoke({'state': history, 'questions': QUESTION})
        route = result.choices['route'].choice
        if route not in ROUTES:
            raise ValueError(f'알 수 없는 요청 유형: {route}')
        return {'route': route}

    async def run_schedule(state):
        result = await schedule_agent.ainvoke({'messages': state['messages']})
        if str(result['messages'][-1].content).startswith('Model call limits exceeded:'):
            return {'messages': [AIMessage(content='요청을 처리하는 동안 도구 호출이 반복되어 중단했습니다. 할 일 목록을 확인한 뒤 날짜와 함께 다시 요청해 주세요.')], 'route': '일정'}
        return {'messages': result['messages'][len(state['messages']):]}

    async def run_discord(state):
        selected_agent = summary_agent if state['route'] == '디스코드_요약' else discord_agent
        result = await selected_agent.ainvoke({'messages': state['messages']})
        if str(result['messages'][-1].content).startswith('Model call limits exceeded:'):
            return {'messages': [AIMessage(content='요청을 처리하는 동안 도구 호출이 반복되어 중단했습니다. 채널의 실행 결과를 확인한 뒤 다시 요청해 주세요.')], 'route': '디스코드'}
        return {'messages': result['messages'][len(state['messages']):]}

    async def general(state):
        answer = await model.ainvoke(state['messages'])
        return {'messages': [answer]}

    graph = StateGraph(State)
    graph.add_node('classify', classify)
    graph.add_node('schedule', run_schedule)
    graph.add_node('discord', run_discord)
    graph.add_node('general', general)
    graph.add_edge(START, 'classify')
    graph.add_conditional_edges('classify', lambda s: s['route'], {'일정': 'schedule', '디스코드': 'discord', '디스코드_요약': 'discord', '일정_디스코드': 'schedule', '디스코드_일정': 'discord', '일반': 'general'})
    graph.add_conditional_edges('schedule', lambda s: 'discord' if s['route'] == '일정_디스코드' else END, {'discord': 'discord', END: END})
    graph.add_conditional_edges('discord', lambda s: 'schedule' if s['route'] == '디스코드_일정' else END, {'schedule': 'schedule', END: END})
    graph.add_edge('general', END)
    return graph.compile(checkpointer=checkpointer)


@asynccontextmanager
async def assistant_runtime(checkpointer):
    """MCP 연결을 유지하는 동안 사용할 그래프와 그룹을 돌려줍니다."""
    env = dotenv_values(ROOT / '.env')
    for key in ('TIMELY_API_KEY', 'UPSTAGE_API_KEY', 'DISCORD_ALERT_CHANNEL_ID'):
        if not env.get(key):
            raise ValueError(f'저장소 맨 위 .env에 {key}가 필요합니다.')
    group = create_group(env)
    async with MCPAdapter(group) as adapter:
        connected_group = adapter.client
        discovered = await adapter.list_tools()
        if 'discord_discord_send_message' not in {t.name for t in discovered}:
            raise RuntimeError('Discord 메시지 전송 도구가 없습니다. MCP 설정을 확인하세요.')
        wrappers = make_discord_send_tools(connected_group.call_tool, env['DISCORD_ALERT_CHANNEL_ID'])
        wrappers.append(make_summary_tool(connected_group.call_tool))
        tools = select_agent_tools(discovered, wrappers)
        model = ChatUpstage(model='solar-mini-4-5', base_url='https://api.upstage.ai/v1', api_key=env['UPSTAGE_API_KEY'], temperature=0)
        classifier = TypeSafeClassifier(model='jev', api_key=env['TIMELY_API_KEY'], base_url='https://api.timelyrouter.ai')
        yield build_graph(tools, model, classifier, checkpointer), connected_group
