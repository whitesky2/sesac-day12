"""mcp.json 의 두 서버(db: mcp-sqlite, python: mcp-python-interpreter)를 ClientGroup 으로 묶어 한 에이전트에 붙이고, 내가 말한 데이터 파일을 분석하게 합니다.

질문에 파일 이름이나 경로(data/chinook.db, data/hm/transactions.csv, 내 CSV 등)를 적으면 에이전트가 표와 열 구조를 먼저 확인하고 SQL 이나 파이썬 코드로 분석합니다.
ClientGroup 으로 묶으면 도구 이름 앞에 서버 이름이 붙습니다(db_sqlite_execute, python_run_python_code).
python 서버에는 격리가 없고 승인 미들웨어가 꺼져 있습니다. 모델이 쓴 코드는 도구 요청에 출력된 뒤 실행됩니다.
이 폴더에서 실행합니다: uv run python analyze_agent.py
질문은 실행한 뒤 직접 입력합니다. 한 번 실행하는 동안의 질문은 한 대화로 이어지고, 빈 줄을 입력하면 끝납니다.
"""

# 예시 질문:
#   data/chinook.db 에서 고객이 3명 이상인 나라마다 고객 1인당 총 구매액을 알려줘.
#   data/hm/transactions.csv 로 월별 매출(price 합계) 추이를 구해 매출이 가장 큰 달을 알려 주고, 판매 채널별 평균 가격도 비교해 줘.
#   (앞 대화에 이어서) 방금 구한 월별 매출 추이를 선 차트로 그려 outputs/ 에 저장해 줘.
#   (앞 대화에 이어서) 지금까지의 분석 결과를 차트와 함께 보고서로 정리해 줘.

import asyncio
import html
import json
import os
import re
import uuid
from pathlib import Path

import aiosqlite
from dotenv import dotenv_values
from fastmcp import Client
from fastmcp.client.group import ClientGroup
from fastmcp.client.transports import StdioTransport
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware, wrap_tool_call
from langchain.mcp import MCPAdapter
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_upstage import ChatUpstage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

# 파일 위치
HERE = Path(__file__).resolve().parent  # 이 실습 폴더. 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
LOG_FILE = HERE / "mcp_server.log"  # 두 서버가 표준 오류에 쓰는 기록을 모으는 파일
CHECKPOINT_DB = HERE / "checkpoint.db"  # 체크포인터가 대화와 멈춘 상태를 저장하는 SQLite 파일

# 붙일 도구와 승인 대상. 묶은 뒤의 바뀐 이름(서버 이름_도구 이름)으로 적습니다
USE_TOOLS = ["db_sqlite_get_catalog", "db_sqlite_execute", "python_run_python_code"]  # 에이전트에 붙일 도구
APPROVAL_TOOL = "python_run_python_code"  # 실행 전에 멈출 도구. 옛 이름(run_python_code)으로 적으면 멈추지 않습니다

# 승인 화면과 거절했을 때 쓰는 글
APPROVAL_NOTE = "모델이 쓴 코드를 이 컴퓨터에서 격리 없이 실행합니다. 코드와 인자를 읽고 승인하거나 거절합니다"  # 멈출 때 보여 주는 안내의 앞 문장
REJECTED_RESULT = "사용자가 코드 실행을 거절해 실행하지 않았습니다."  # 거절한 도구 요청의 결과로 대화에 남기는 글
REJECTED_ANSWER = "코드 실행을 거절해 이 질문을 끝냈습니다."  # 거절한 질문의 답으로 대화에 남기는 글

# 모델에 주는 역할과 도구 사용 규칙
SYSTEM_PROMPT = """역할: 내 데이터 파일을 분석하는 도우미입니다.
도구 사용: 사용자가 말한 파일이나 DB 의 구조(표, 열)를 먼저 확인하고, SQL 이나 파이썬 코드로 분석합니다.
파이썬 도구는 호출마다 별도 프로세스에서 실행하므로 변수는 유지되지 않습니다. 필요한 import 와 데이터 읽기를 각 호출에 포함합니다.
차트는 matplotlib 로 그려 outputs/ 폴더에 png 로 저장하고 저장한 경로를 답에 적습니다.
차트는 요청하지 않으면 그리지 않습니다.
 한글이 깨지지 않게 글꼴을 지정합니다(Windows 는 Malgun Gothic, Mac 은 AppleGothic, axes.unicode_minus 는 False).
보고서를 요청하면 분석 요약, 표, 차트를 담은 마크다운 보고서를 outputs/report.md 로 저장하고, 차트는 같은 폴더의 png 파일 이름으로 넣습니다."""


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
                          cwd=str(HERE),  # args 의 상대 경로(data/chinook.db, --dir 의 .)를 이 폴더 기준으로 찾습니다
                          log_file=LOG_FILE)  # 서버가 표준 오류에 쓰는 기록을 화면 대신 이 파일에 모읍니다


def html_rows(text):
    """mcp-sqlite 가 돌려준 HTML 표 글을 "값 | 값" 꼴의 줄 리스트로 바꿉니다."""
    rows = re.findall(r"<tr>(.*?)</tr>", text, re.S)  # 표의 한 줄
    return [" | ".join(html.unescape(cell) for cell in re.findall(r"<t[hd]>(.*?)</t[hd]>", row, re.S)) for row in rows]  # 줄마다 칸의 값을 " | " 로 잇습니다


def tool_text(content):
    """도구 결과 내용을 글 하나로 바꿔 돌려줍니다."""
    if isinstance(content, list):  # MCP 도구 결과는 [{"type": "text", "text": ...}] 꼴의 블록 리스트로 옵니다
        content = " ".join(block.get("text", "") for block in content if isinstance(block, dict))
    if str(content).startswith("<table>"):  # db_sqlite_execute 결과 표는 줄마다 " / " 로 잇습니다
        return " / ".join(html_rows(str(content)))
    return str(content).strip()  # 코드 실행 결과는 pandas 표가 읽히도록 줄 바꿈을 그대로 둡니다


def show_steps(messages):
    """새로 생긴 메시지에서 부른 도구와 인자, 도구 결과의 앞부분을 차례로 출력합니다."""
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:  # 모델이 보낸 도구 요청: 도구 이름과 인자
            for call in message.tool_calls:
                print(f"[도구 요청] {call['name']}")
                args = dict(call["args"])
                if call["name"] == APPROVAL_TOOL:
                    args.update(execution_mode="subprocess", timeout=120)
                for key, value in args.items():
                    print(f"  {key}: {value}")
        elif isinstance(message, ToolMessage):  # 서버의 도구가 돌려준 결과(조회 결과, 코드 실행 출력)
            print(f"[도구 결과] {tool_text(message.content)[:1000]}")




async def ask_approval(interrupts):
    """멈춘 코드 실행 요청마다 인자와 코드를 보여 주고 y 나 n 을 받아, 요청 차례대로 결정 목록을 돌려줍니다."""
    decisions = []  # 승인을 기다리는 요청과 같은 차례로 결정을 하나씩 담습니다(승인 미들웨어가 받는 꼴)
    for item in interrupts:  # interrupts: 에이전트가 멈춘 지점 목록(result["__interrupt__"])
        for request in item.value["action_requests"]:  # 승인을 기다리는 도구 요청 목록. 요청마다 도구 이름(name)과 인자(args)
            print(f"\n[승인 대기] {request['name']}")
            print(APPROVAL_NOTE)
            args = dict(request["args"])
            code = args.pop("code", "")  # 코드는 여러 줄이라 따로 꺼내 맨 아래에 통째로 보입니다
            for key, value in args.items():  # 나머지 인자(execution_mode, save_as 등)도 모두 봅니다
                print(f"  {key}: {value}")
            print("  code:")
            print(code)
            try:
                answer = (await asyncio.to_thread(input, "이 코드를 실행할까요? (y/n): ")).strip().lower()
            except EOFError:  # 입력을 받을 수 없으면 실행하지 않습니다
                answer = "n"
            decisions.append({"type": "approve" if answer in ("y", "ㅛ") else "reject"})  # 한글 입력 상태에서 누른 y(ㅛ)도 승인으로 받습니다
    return decisions  # main 이 Command(resume={"decisions": ...}) 로 넘겨 멈춘 곳에서 이어 갑니다


async def close_rejected(agent, config, message):
    """거절한 질문을 대화에서 마무리하고, 대화에 더한 메시지 수를 돌려줍니다."""
    # 멈춘 모델 메시지의 도구 요청마다 "실행하지 않음" 결과를 붙입니다. 결과 없는 도구 요청이 남으면 다음 질문 때 모델 API 가 요청을 거절할 수 있습니다
    results = [ToolMessage(REJECTED_RESULT, tool_call_id=call["id"], status="error") for call in message.tool_calls]
    # 결과와 마무리 답을 모델이 쓴 것처럼(as_node="model") 대화에 넣습니다. 모델을 다시 부르지 않으므로 다른 도구로 어림 계산을 하지 않습니다
    await agent.aupdate_state(config, {"messages": [*results, AIMessage(REJECTED_ANSWER)]}, as_node="model")
    return len(results) + 1


@wrap_tool_call
async def run_python_in_subprocess(request, handler):
    """inline 실행에서 matplotlib 이 멈추는 문제를 피하고 실행 시간 제한을 적용합니다."""
    if request.tool_call["name"] == APPROVAL_TOOL:
        call = {**request.tool_call, "args": {**request.tool_call["args"], "execution_mode": "subprocess", "timeout": 120}}
        request = request.override(tool_call=call)
    return await handler(request)


async def main():
    """두 서버의 도구를 에이전트에 붙이고 질문마다 실행 과정을 스트리밍합니다."""
    load_env()
    llm = ChatUpstage(model="solar-mini-4-5", base_url="https://api.upstage.ai/v1", temperature=0)
    # mcp.json 의 두 서버를 묶습니다. 키가 서버 이름이고, 도구 이름 앞에 "서버 이름_" 이 붙습니다
    group = ClientGroup({"db": Client(server_transport("db"), timeout=300),  # db: chinook.db 에 연결한 mcp-sqlite. timeout: 요청 하나를 기다리는 최대 시간(초)
                         "python": Client(server_transport("python"), timeout=300)})  # python: 이 폴더에서 코드를 실행하는 mcp-python-interpreter
    
    # # 코드 실행 도구 앞에서만 멈추고, 승인(approve)과 거절(reject)만 받습니다
    # approval = HumanInTheLoopMiddleware(interrupt_on={APPROVAL_TOOL: {"allowed_decisions": ["approve", "reject"]}},
    #                                     description_prefix=APPROVAL_NOTE)  # 멈춘 요청의 설명 앞에 붙는 안내 문장
    
    # 대화를 저장할 checkpoint.db 를 열고, 묶은 두 서버를 띄워 연결합니다. 블록을 나오면 둘 다 닫고 서버를 끕니다
    async with aiosqlite.connect(CHECKPOINT_DB) as conn, MCPAdapter(group) as adapter:
        checkpointer = AsyncSqliteSaver(conn)  # 대화와 멈춘 상태를 저장합니다. 승인 뒤 이어 가기와 앞 대화 이어 묻기에 씁니다
        all_tools = await adapter.list_tools()  # 두 서버의 도구를 서버 이름이 붙은 LangChain 도구로 받습니다
        tools = [tool for tool in all_tools if tool.name in USE_TOOLS]  # 읽기 전용 표시가 없으므로 이름으로 골라 나머지는 붙이지 않습니다
        print("서버가 내놓은 도구:", len(all_tools), "개")
        print("붙인 도구:", [tool.name for tool in tools])

        from langchain.agents.middleware import ModelCallLimitMiddleware
        AGENT_LIMIT = [ModelCallLimitMiddleware(run_limit=30)]

        agent = create_agent(llm, tools, system_prompt=SYSTEM_PROMPT, checkpointer=checkpointer,
                             middleware=[run_python_in_subprocess, *AGENT_LIMIT])

        # 실행마다 새 대화를 하나 만들고, 이 실행 안의 질문은 모두 이 대화로 이어 묻습니다
        thread_id = f"analysis-{uuid.uuid4().hex[:8]}"  # 대화 id. 실행할 때마다 새로 만듭니다
        config = {"configurable": {"thread_id": thread_id}}  # thread_id: 대화와 멈춘 상태를 저장하고 꺼낼 때 쓰는 이름
        print("thread_id(대화 id):", thread_id)
        while True:  # 빈 줄을 입력할 때까지 질문을 받습니다
            # 입력을 기다리는 동안 멈춰 있는 input 을 다른 스레드에서 받아, MCP 서버 연결이 도는 이벤트 루프를 막지 않습니다
            question = (await asyncio.to_thread(input, "\n질문(끝내려면 빈 줄): ")).strip()
            if not question:  # 빈 줄이면 대화를 끝냅니다
                break
            # messages 는 모델의 글 조각, updates 는 완성된 도구 요청과 결과를 전달합니다.
            writing = False
            async for mode, event in agent.astream(
                {"messages": [HumanMessage(question)]}, config, stream_mode=["messages", "updates"]
            ):
                if mode == "messages":
                    message, metadata = event
                    if isinstance(message, AIMessage) and metadata.get("langgraph_node") == "model":
                        text = message.text
                        if text:
                            if not writing:
                                print("[답] ", end="", flush=True)
                                writing = True
                            print(text, end="", flush=True)
                elif mode == "updates":
                    for update in event.values():
                        if not isinstance(update, dict):
                            continue
                        messages = update.get("messages", [])
                        if any((isinstance(m, AIMessage) and m.tool_calls) or isinstance(m, ToolMessage) for m in messages):
                            if writing:
                                print()
                                writing = False
                            show_steps(messages)
            if writing:
                print()


asyncio.run(main())
