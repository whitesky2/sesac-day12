# 실행: 이 실습 폴더에서 uv run python tests/test_career_server.py
"""테스트 파일: 모델 없이 career_server.py 를 띄워 도구 목록과 읽기 전용 표시를 보고, 도구를 직접 불러 봅니다.

days_until 을 아직 만들지 않았으면 "아직 서버에 없는 도구입니다" 가 나옵니다.
"""

import asyncio
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

HERE = Path(__file__).resolve().parent.parent  # 이 실습 폴더(tests 의 한 단계 위). 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
SERVER = HERE / "career_server.py"  # 띄울 서버 파일
LOG_FILE = HERE / "mcp_server.log"  # 서버가 표준 오류에 쓰는 기록을 모으는 파일
COVER_LETTER = "저는 축제 기획 동아리에서 참가자 설문을 분석해 다음 해 프로그램을 바꾼 경험이 있습니다. 이 경험으로 데이터를 근거로 결정하는 습관을 길렀습니다."
SAMPLE_ARGS = {  # 도구 이름: 직접 불러 볼 인자
    "count_chars": {"text": COVER_LETTER,      # 글자 수를 셀 자기소개서 글
                    "limit": 50},              # 글자 수 제한. 공백 포함 50자를 넘는지도 알려 줍니다
    "days_until": {"deadline": "2026-12-31"},  # 남은 날을 셀 마감일(YYYY-MM-DD)
    "days_until": {"deadline": "2026/12/31"},  # 남은 날을 셀 마감일(YYYY-MM-DD)
}


async def show_tools(client):
    """연결한 서버의 도구 목록을 출력하고, 도구마다 SAMPLE_ARGS 의 인자로 직접 부릅니다."""
    tools = await client.list_tools()  # 서버가 내놓은 도구의 이름, 설명, 인자, 표시를 받습니다
    print("도구 목록")
    for tool in tools:
        read_only = tool.annotations.read_only_hint if tool.annotations else None
        print(f"- {tool.name} (읽기 전용 표시: {read_only}): {tool.description}")
        print(f"  인자: {list(tool.input_schema['properties'])}")
    print()
    names = [tool.name for tool in tools]
    for name, args in SAMPLE_ARGS.items():
        if name not in names:
            print(f"{name}: 아직 서버에 없는 도구입니다. career_server.py 의 TODO 를 채웁니다.")
            continue
        # 모델 없이 name 도구를 args 인자로 실행합니다. count_chars 는 글의 글자 수를, days_until 은 마감까지 남은 날을 셉니다
        result = await client.call_tool(name, args)
        shown = ", ".join(f"{key}={value!r}" for key, value in args.items())  # 이름=값 꼴로 인자를 보입니다
        print(f"{name}({shown}) -> {result.content[0].text}")


async def main():
    """서버를 띄워 연결하고 도구를 확인합니다. 서버가 멈추면 서버 기록의 끝부분을 보여 줍니다."""
    transport = StdioTransport(command=sys.executable,  # 지금 실행 중인 파이썬(.venv)으로 서버를 띄웁니다
                               args=[str(SERVER)], log_file=LOG_FILE)
    try:
        async with Client(transport) as client:  # 서버를 띄우고 연결합니다. 블록을 나오면 서버를 끕니다
            await show_tools(client)
    except Exception as error:  # career_server.py 에 오류가 있으면 서버가 바로 꺼져 연결이 끊깁니다
        print(f"서버가 멈췄습니다({type(error).__name__}). 진짜 원인은 서버 기록 {LOG_FILE.name} 의 끝부분입니다.")
        if LOG_FILE.exists():
            print("\n".join(LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]))


asyncio.run(main())
