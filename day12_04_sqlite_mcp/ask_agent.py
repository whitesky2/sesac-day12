"""mcp-sqlite(SQLite MCP 서버)의 도구를 에이전트에 붙여, 자연어 질문을 SQL 조회로 바꿔 답하게 합니다.

서버를 띄우는 명령과 인자는 mcp.json 에 적혀 있고, 이 스크립트가 그 파일을 읽어 서버를 띄웁니다.
이 폴더에서 실행합니다: uv run python ask_agent.py
질문은 실행한 뒤 직접 입력합니다. 한 번 실행하는 동안의 질문은 한 대화로 이어지고, 빈 줄을 입력하면 끝납니다.
"""

# 예시 질문:
#   장르별 매출 합계 상위 5개를 알려 줘.
#   고객이 사는 나라 가운데 매출 합계가 가장 큰 나라는 어디고, 주문은 몇 건이야?
#   직원별로 담당 고객 수와 그 고객들의 매출 합계를 알려 줘.
#   (앞 대화에 이어서) 그 나라 고객 가운데 구매액이 가장 큰 사람은 누구야?

import asyncio
import html
import json
import os
import re
import uuid
from pathlib import Path

import aiosqlite
from dotenv import dotenv_values
from fastmcp.client.transports import StdioTransport
from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_upstage import ChatUpstage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

# 파일 위치
HERE = Path(__file__).resolve().parent  # 이 실습 폴더. 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
LOG_FILE = HERE / "mcp_server.log"  # 서버가 표준 오류에 쓰는 기록을 모으는 파일
CHECKPOINT_DB = HERE / "checkpoint.db"  # 체크포인터가 대화를 저장하는 SQLite 파일

# 모델에 주는 역할과 도구 사용 규칙
SYSTEM_PROMPT = """역할: 음반 가게 예시 SQLite DB(chinook)에서 질문에 맞는 데이터를 찾아 답하는 도우미입니다.
도구 사용: 먼저 sqlite_get_catalog 로 표와 열, 열 설명을 확인한 뒤 sqlite_execute 로 SELECT 문을 실행합니다.
데이터를 바꾸는 SQL 은 쓰지 않습니다. 금액은 달러입니다.
터미널에 출력하므로 마크다운 기호(**, #, 표)와 긴 줄표 기호 없이 씁니다."""


def load_env():
    """이 폴더에서 위로 올라가며 .env 와 pyproject.toml 이 함께 있는 저장소 맨 위 폴더를 찾아 그 .env 를 환경 변수로 둡니다. 없으면 가장 가까운 위쪽 .env 를 읽습니다."""
    folders = [HERE, *HERE.parents]  # 이 폴더부터 맨 위 폴더까지
    tops = [folder for folder in folders if (folder / ".env").is_file() and (folder / "pyproject.toml").is_file()]  # 저장소 맨 위
    nearest = [folder for folder in folders if (folder / ".env").is_file()]  # 맨 위를 못 찾으면 가장 가까운 위쪽 .env
    for folder in (tops or nearest)[:1]:  # 찾은 폴더 하나의 .env 만 읽습니다
        for key, value in dotenv_values(folder / ".env").items():  # 키 이름과 값(UPSTAGE_API_KEY 등)
            if value:  # 빈 값은 쓰지 않습니다
                os.environ[key] = value


def server_transport(name):
    """mcp.json 에서 이름이 name 인 서버의 설정을 읽어 stdio 연결을 만듭니다."""
    servers = json.loads((HERE / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]  # 서버 이름 -> command, args, env
    return StdioTransport(**servers[name],  # command, args, env 를 같은 이름의 인자로 넘깁니다
                          cwd=str(HERE),  # args 의 상대 경로(data/chinook.db)를 이 폴더 기준으로 찾습니다
                          log_file=LOG_FILE)  # 서버가 표준 오류에 쓰는 기록을 화면 대신 이 파일에 모읍니다


def html_rows(text):
    """mcp-sqlite 가 돌려준 HTML 표 글을 "값 | 값" 꼴의 줄 리스트로 바꿉니다."""
    rows = re.findall(r"<tr>(.*?)</tr>", text, re.S)  # 표의 한 줄
    return [" | ".join(html.unescape(cell) for cell in re.findall(r"<t[hd]>(.*?)</t[hd]>", row, re.S)) for row in rows]  # 줄마다 칸의 값을 " | " 로 잇습니다


def tool_text(content):
    """도구 결과 내용을 글 하나로 바꾸고 공백을 줄여 돌려줍니다."""
    if isinstance(content, list):  # MCP 도구 결과는 [{"type": "text", "text": ...}] 꼴의 블록 리스트로 옵니다
        content = " ".join(block.get("text", "") for block in content if isinstance(block, dict))
    if str(content).startswith("<table>"):  # sqlite_execute 결과 표는 줄마다 " / " 로 잇습니다
        return " / ".join(html_rows(str(content)))
    return " ".join(str(content).split())


def show_steps(messages):
    """이번 질문으로 새로 생긴 메시지에서 부른 도구와 인자, 도구 결과의 앞부분, 마지막 답을 차례로 출력합니다."""
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:  # 모델이 보낸 도구 요청: 도구 이름과 인자(sqlite_execute 는 SQL)
            for call in message.tool_calls:
                print(f"[도구 요청] {call['name']}")
                for key, value in call["args"].items():
                    print(f"  {key}: {value}")
        elif isinstance(message, ToolMessage):  # 서버의 도구가 돌려준 결과(표와 열 설명, 조회 결과)
            print(f"[도구 결과] {tool_text(message.content)[:300]}")
    print("[답]", messages[-1].content)  # 마지막 메시지가 모델의 답입니다


async def main():
    """mcp.json 의 sqlite 서버를 띄워 도구를 에이전트에 붙이고, 입력한 질문마다 실행해 한 대화로 이어 갑니다."""
    load_env()
    llm = ChatUpstage(model="solar-mini-4-5", base_url="https://api.upstage.ai/v1", temperature=0)
    # 대화를 저장할 checkpoint.db 를 열고, mcp.json 대로 서버를 띄워 연결합니다. 블록을 나오면 둘 다 닫고 서버를 끕니다
    async with aiosqlite.connect(CHECKPOINT_DB) as conn, MCPAdapter(server_transport("sqlite")) as adapter:
        checkpointer = AsyncSqliteSaver(conn)  # thread_id 별로 대화의 메시지를 checkpoint.db 에 저장합니다
        tools = await adapter.list_tools()  # 서버의 MCP 도구(sqlite_get_catalog, sqlite_execute)를 LangChain 도구로 바꿔 받습니다
        print("붙인 도구:", [tool.name for tool in tools])
        agent = create_agent(llm, tools, system_prompt=SYSTEM_PROMPT,
                             checkpointer=checkpointer)  # 같은 thread_id 로 부르면 저장된 앞 대화에 이어 갑니다

        # 실행마다 새 대화를 하나 만들고, 이 실행 안의 질문은 모두 이 대화로 이어 묻습니다
        thread_id = f"chat-{uuid.uuid4().hex[:8]}"  # 대화 id. 실행할 때마다 새로 만듭니다
        config = {"configurable": {"thread_id": thread_id}}  # thread_id: 체크포인터가 대화를 저장하고 꺼낼 때 쓰는 이름
        print("thread_id(대화 id):", thread_id)
        shown = 0  # 지금까지 출력한 메시지 수. 결과에는 앞 대화의 메시지도 함께 오므로 이만큼 건너뜁니다
        while True:  # 빈 줄을 입력할 때까지 질문을 받습니다
            # 입력을 기다리는 동안 멈춰 있는 input 을 다른 스레드에서 받아, MCP 서버 연결이 도는 이벤트 루프를 막지 않습니다
            question = (await asyncio.to_thread(input, "\n질문(끝내려면 빈 줄): ")).strip()
            if not question:  # 빈 줄이면 대화를 끝냅니다
                break
            # 질문을 사람 메시지로 넣습니다. 체크포인터가 앞 대화를 함께 모델에 전달하고, 모델이 sqlite_get_catalog 로 표를 보고 sqlite_execute 로 SELECT 문을 실행해 답합니다
            result = await agent.ainvoke({"messages": [HumanMessage(question)]},
                                         config)  # 이 실행의 thread_id
            show_steps(result["messages"][shown:])  # 이번 질문으로 새로 생긴 메시지만 출력합니다
            shown = len(result["messages"])


asyncio.run(main())
