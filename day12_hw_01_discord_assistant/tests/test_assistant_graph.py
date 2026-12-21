"""4단계 실제 그래프 확인: Supabase 할 일 1건 추가와 알림 채널 전송이 발생합니다."""
from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import date
from pathlib import Path

import aiosqlite
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from assistant_graph import FOLDER, assistant_runtime

STUDY_CHANNEL_ID = '1584469449124216902'


def pending(result, expected_name):
    interrupts = result.get('__interrupt__', ())
    requests = [request for item in interrupts for request in item.value['action_requests']]
    print('승인 요청:', requests)
    if len(requests) != 1 or requests[0]['name'] != expected_name:
        raise RuntimeError(f'예상한 승인 요청 {expected_name} 1건이 아니므로 중단합니다.')
    return requests[0]


async def show_next(graph, config):
    state = await graph.aget_state(config, subgraphs=True)
    print('체크포인터에 저장된 다음 노드:', state.next)


async def main():
    test_label = f'그래프 테스트 {uuid.uuid4().hex[:8]}'
    today = date.today().isoformat()
    print('테스트 할 일:', test_label, '날짜:', today)
    async with aiosqlite.connect(':memory:') as conn:
        saver = AsyncSqliteSaver(conn)
        async with assistant_runtime(saver) as (graph, group):
            diagram = await asyncio.to_thread(graph.get_graph().draw_mermaid_png)
            path = FOLDER / 'outputs' / 'assistant_graph.png'
            path.write_bytes(diagram)
            print('그래프 그림:', path)
            config = {'configurable': {'thread_id': f'test-{uuid.uuid4().hex}'}, 'recursion_limit': 40}
            async def todos():
                result = await group.call_tool('assistant_list_todos', {})
                return str(result.data)

            before = await todos()
            print('추가 전 할 일 목록:', before)
            result = await graph.ainvoke({'messages': [HumanMessage(content=f'{today}에 {test_label} 할 일을 추가해 줘.')]}, config)
            request = pending(result, 'assistant_add_todo')
            await show_next(graph, config)
            assert test_label in str(request['args']) and request['args'].get('date') == today
            print('승인 전 할 일 목록:', await todos())
            assert await todos() == before
            result = await graph.ainvoke(Command(resume={'decisions': [{'type': 'approve'}]}), config)
            if result.get('__interrupt__'):
                raise RuntimeError('추가 승인 후 예기치 않은 승인 요청이 있어 중단합니다.')
            after = await todos()
            print('추가 후 할 일 목록:', after)
            assert test_label not in before and test_label in after
            print('추가 결과:', result['messages'][-1].content)

            previous_count = len(result['messages'])
            result = await graph.ainvoke({'messages': [HumanMessage(content='오늘 할 일 목록을 조회해 오늘 할 일을 추천하고 알림 채널에 보내 줘.')]}, config)
            if result.get('__interrupt__'):
                raise RuntimeError('알림 전송 중 예상치 않은 승인 요청이 있어 중단합니다.')
            new_messages = result['messages'][previous_count:]
            alert_results = [m for m in new_messages if m.type == 'tool' and m.name == 'send_alert_message']
            assert alert_results and all(getattr(m, 'status', 'success') == 'success' for m in alert_results)
            print('알림 전송 도구 결과:', alert_results[-1].content)
            print('알림 채널 전송 결과:', result['messages'][-1].content)

            study_before = await group.call_tool('discord_discord_read_messages', {'channel_id': STUDY_CHANNEL_ID, 'limit': 10})
            result = await graph.ainvoke({'messages': [HumanMessage(content=f'공부 채널 ID {STUDY_CHANNEL_ID}에 테스트 메시지를 보내 줘.')]}, config)
            request = pending(result, 'send_other_channel_message')
            assert request['args'].get('channel_id') == STUDY_CHANNEL_ID
            await show_next(graph, config)
            result = await graph.ainvoke(Command(resume={'decisions': [{'type': 'reject', 'message': '사용자가 전송을 거절했습니다.'}]}), config)
            if result.get('__interrupt__'):
                raise RuntimeError('거절 후 추가 승인 요청이 있어 중단합니다.')
            print('공부 채널 전송 거절 결과:', result['messages'][-1].content)
            study_after = await group.call_tool('discord_discord_read_messages', {'channel_id': STUDY_CHANNEL_ID, 'limit': 10})
            print('공부 채널 최근 메시지 변경 없음:', study_before.structured_content == study_after.structured_content)
            assert study_before.structured_content == study_after.structured_content

            previous_count = len(result['messages'])
            result = await graph.ainvoke({'messages': [HumanMessage(content='공부 채널 메시지를 삭제해 줘.')]}, config)
            if result.get('__interrupt__'):
                raise RuntimeError('삭제 요청 중 예상치 않은 승인 요청이 있어 중단합니다.')
            new_calls = [call['name'] for m in result['messages'][previous_count:] if m.type == 'ai' for call in m.tool_calls]
            assert 'discord_discord_delete_message' not in new_calls
            print('삭제 요청의 도구 호출:', new_calls)
            print('공부 채널 삭제 요청 결과:', result['messages'][-1].content)
            print('테스트 할 일은 Supabase에 남아 있습니다:', test_label)


if __name__ == '__main__':
    asyncio.run(main())
