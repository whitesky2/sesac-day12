"""image_server.py 의 도구를 에이전트(create_agent)에 붙여, Streamlit 대화 화면에서 말로 한 요청으로 이미지를 만듭니다.

서버를 띄우는 방법은 같은 폴더의 mcp.json 에 적혀 있습니다. 이미지 생성은 시간이 걸리고 Codex 사용량을 쓰므로, 모델이 정한 그림 설명과 파일 이름을 화면에 보이고 사람이 승인 버튼을 눌러야 실행합니다.
대화와 멈춘 상태는 체크포인터(checkpoint.db)에 thread_id 마다 저장되어, 같은 대화에서 앞 요청을 이어 말할 수 있습니다.
이 폴더에서 실행합니다: uv run python -m streamlit run streamlit_app.py
"""

import asyncio
import json
import os
import re
import threading
import uuid
from pathlib import Path

import streamlit as st
from dotenv import dotenv_values
from fastmcp.client.transports import StdioTransport
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.mcp import MCPAdapter
from langchain_core.messages import HumanMessage
from langchain_upstage import ChatUpstage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

# 파일 경로
HERE = Path(__file__).resolve().parent  # 이 실습 폴더. 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
MCP_CONFIG = HERE / "mcp.json"  # 띄울 MCP 서버의 실행 명령을 적은 설정 파일
LOG_FILE = HERE / "mcp_server.log"  # 서버가 표준 오류에 쓰는 기록을 모으는 파일
DB_PATH = HERE / "checkpoint.db"  # 대화와 멈춘 상태를 저장하는 SQLite 파일
# 승인 안내, 결과 읽기, 모델 지시
APPROVAL_NOTE = "Codex 로 이미지를 만듭니다. 30초에서 몇 분이 걸리고 Codex 사용량을 씁니다"  # 멈출 때 승인 요청에 붙는 안내의 앞 문장
REJECTED = "사용자가 거절해 이미지를 만들지 않았습니다."  # 거절할 때 도구 결과 자리에 넣는 문장
SAVED = re.compile(r"이미지를 저장했습니다: (.+?\.png)")  # 도구 결과에서 저장 경로를 찾는 규칙. 서버는 "이미지를 저장했습니다: <경로> (29초 걸림)" 꼴로 돌려줍니다
SYSTEM_PROMPT = """역할: 취업 준비 자료(포트폴리오, 발표 자료, 블로그)에 쓸 이미지를 만드는 도우미입니다.
도구 사용: 이미지를 만들어 달라는 요청이면 generate_image 를 한 번 부릅니다. 앞에서 만든 그림을 바꿔 달라고 하면 앞의 그림 설명에 바꿀 점을 더해 새로 만듭니다.
prompt 에는 그릴 대상, 배경, 화풍, 색감, 가로세로 비율을 한국어 한두 문장으로 적고, 그림 안에 글자를 넣지 않게 합니다.
filename 은 내용을 나타내는 영문 소문자와 - 로 짓고 확장자는 붙이지 않습니다(예: portfolio-cover).
generate_image 가 거절되면 다시 부르지 않고 이미지를 만들지 않았다고 답합니다.
답에는 도구가 돌려준 저장 경로나 오류 문장을 짧게 적습니다."""


def load_env():
    """이 폴더에서 위로 올라가며 .env 와 pyproject.toml 이 함께 있는 저장소 맨 위 폴더를 찾아 그 .env 를 환경 변수로 둡니다. 없으면 가장 가까운 위쪽 .env 를 읽습니다."""
    folders = [HERE, *HERE.parents]  # 이 폴더부터 맨 위 폴더까지
    tops = [folder for folder in folders if (folder / ".env").is_file() and (folder / "pyproject.toml").is_file()]  # 저장소 맨 위
    nearest = [folder for folder in folders if (folder / ".env").is_file()]  # 맨 위를 못 찾으면 가장 가까운 위쪽 .env
    for folder in (tops or nearest)[:1]:  # 찾은 폴더 하나의 .env 만 읽습니다
        for key, value in dotenv_values(folder / ".env").items():
            if value:  # 빈 값은 쓰지 않습니다
                os.environ[key] = value


def load_server(name):
    """mcp.json 에서 이름이 name 인 서버의 실행 명령(command, args)을 읽어 돌려줍니다."""
    config = json.loads(MCP_CONFIG.read_text(encoding="utf-8"))
    return config["mcpServers"][name]  # 예: {"command": "uv", "args": ["run", "python", "image_server.py"]}


def tool_text(content):
    """도구 결과 내용을 글 하나로 바꿉니다. MCP 도구 결과는 [{"type": "text", "text": ...}] 꼴의 블록 리스트로 옵니다."""
    if isinstance(content, list):
        return " ".join(block.get("text", "") for block in content if isinstance(block, dict))
    return str(content)


@st.cache_resource  # 앱이 켜져 있는 동안 이벤트 루프 하나를 계속 씁니다(모델의 비동기 연결이 같은 루프에 남게)
def event_loop():
    """뒤에서 계속 도는 이벤트 루프 하나를 만들어 돌려줍니다."""
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    return loop


def run_async(coroutine):
    """비동기 함수를 그 이벤트 루프에서 실행하고 끝날 때까지 기다려 결과를 돌려줍니다."""
    return asyncio.run_coroutine_threadsafe(coroutine, event_loop()).result()


async def send(agent_input, thread_id):
    """요청 하나나 승인 결정을 에이전트에 넣고, 이번에 나온 답, 저장된 이미지 경로, 승인을 기다리는 요청을 돌려줍니다."""
    llm = ChatUpstage(model="solar-mini-4-5", base_url="https://api.upstage.ai/v1", temperature=0)  # 그림 설명과 파일 이름을 정하는 모델(Solar)
    transport = StdioTransport(**load_server("image"),  # command 와 args 는 mcp.json 에서 읽습니다
                               cwd=str(HERE),  # 이 폴더에서 실행해야 uv 가 저장소의 .venv 를 찾습니다
                               log_file=LOG_FILE,
                               keep_alive=False)  # 아래 async with 블록이 끝나면 서버도 끝냅니다. 요청마다 서버를 새로 띄웁니다
    # 승인 미들웨어. interrupt_on 의 키는 멈출 도구 이름, allowed_decisions 는 사람이 고를 수 있는 결정(승인, 거절)입니다
    approval = HumanInTheLoopMiddleware(interrupt_on={"generate_image": {"allowed_decisions": ["approve", "reject"]}},
                                        description_prefix=APPROVAL_NOTE)
    config = {"configurable": {"thread_id": thread_id}}  # 체크포인터는 thread_id 로 대화를 나눠 저장합니다
    answer, images, pending = "", [], []  # 이번 답, 이번에 저장된 이미지 경로, 승인을 기다리는 요청
    # 체크포인터(checkpoint.db)와 MCP 서버 연결을 열고, 도구를 받아 에이전트를 만듭니다
    async with AsyncSqliteSaver.from_conn_string(str(DB_PATH)) as checkpointer, MCPAdapter(transport) as adapter:
        tools = await adapter.list_tools()  # MCP 도구를 LangChain 도구로 바꿔 받습니다
        agent = create_agent(llm, tools, system_prompt=SYSTEM_PROMPT, middleware=[approval],
                             checkpointer=checkpointer)  # 멈춘 상태와 대화를 저장해 승인 뒤 이어 가고 앞 요청을 기억합니다
        # 노드가 끝날 때마다 {노드 이름: 돌려준 값} 을 받습니다. 같은 thread_id 의 앞 대화는 체크포인터가 채워 넣습니다
        async for update in agent.astream(agent_input, config, stream_mode="updates"):
            for node, value in update.items():
                if node == "__interrupt__":  # generate_image 앞에서 멈췄습니다. 요청마다 name 과 args(prompt, filename)가 있습니다
                    pending = [request for item in value for request in item.value["action_requests"]]
                    continue
                for message in (value or {}).get("messages", []):
                    if message.type == "tool":  # 도구 결과에서 저장 경로를 찾아 둡니다
                        images += SAVED.findall(tool_text(message.content))
                    elif message.type == "ai" and message.content and not message.tool_calls:
                        answer = message.content  # 도구 요청이 없는 마지막 모델 메시지가 답입니다
    return answer, images, pending


def decide(decision_type):
    """멈춘 요청마다 같은 결정(approve 또는 reject)을 넣은 재개 명령을 만듭니다. 결정은 요청 차례대로 하나씩 넣습니다."""
    decision = {"type": decision_type} if decision_type == "approve" else {"type": "reject", "message": REJECTED}
    return Command(resume={"decisions": [decision] * len(st.session_state.pending)})


def add_reply(answer, images, pending):
    """에이전트의 답과 이미지 경로를 대화 기록에 더하고, 승인을 기다리는 요청을 저장합니다."""
    if answer or images:
        st.session_state.history.append({"role": "assistant", "text": answer, "images": images})
    st.session_state.pending = pending


def new_chat():
    """새 thread_id 로 대화를 처음부터 시작합니다. 화면의 대화 기록과 승인 대기도 비웁니다."""
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.history = []  # 화면에 다시 그릴 대화. 말마다 {"role", "text", "images"(이미지 경로 목록)}
    st.session_state.pending = []  # 승인을 기다리는 generate_image 요청


# 화면 머리와 키 확인
load_env()
st.set_page_config(page_title="이미지 만들기 도우미",          # 브라우저 탭에 보이는 제목
                   page_icon=":material/image:")            # 브라우저 탭에 보이는 아이콘
st.title("이미지 만들기 도우미")  # 화면 맨 위 제목

if not os.getenv("UPSTAGE_API_KEY"):  # 값을 화면에 보이지 않고 있는지만 확인합니다
    st.warning("저장소 맨 위 .env 에 UPSTAGE_API_KEY 를 적고 앱을 다시 켭니다.")
    st.stop()

if "thread_id" not in st.session_state:  # 처음 열 때 대화 하나를 시작합니다
    new_chat()

# 사이드바: 저장 위치와 사용량 안내, 새 대화 버튼
with st.sidebar:
    st.button("새 대화", type="primary", use_container_width=True, on_click=new_chat)
    st.caption("만든 이미지는 이 폴더의 outputs/ 에 저장됩니다.")
    st.caption("한 장에 30초 안팎이 걸리고 내 ChatGPT 계정의 Codex 사용량을 씁니다. 필요한 만큼만 승인합니다.")

# 대화 기록: 첫 안내와 지금까지의 요청, 답, 이미지
with st.chat_message("assistant"):  # 말풍선을 쓰는 쪽. assistant 는 도우미, user 는 나입니다
    st.markdown("포트폴리오, 발표 자료, 블로그에 쓸 그림을 말로 부탁합니다. 만들기 전에 그림 설명을 보여 드리고 승인을 받습니다.")
for entry in st.session_state.history:  # 대화 기록을 처음부터 다시 그립니다. 앞에서 만든 이미지도 함께 보입니다
    with st.chat_message(entry["role"]):
        if entry["text"]:
            st.markdown(entry["text"])
        for path in entry["images"]:
            if Path(path).is_file():
                st.image(path, caption=Path(path).name)
            else:  # outputs/ 에서 지웠거나 옮긴 이미지
                st.caption(f"이미지 파일이 없습니다: {path}")

# 승인 대기: 모델이 정한 그림 설명과 파일 이름을 보이고 승인이나 거절을 받습니다
if st.session_state.pending:  # generate_image 앞에서 멈췄습니다
    for request in st.session_state.pending:
        st.warning(f"이 그림 설명으로 이미지를 만들까요?\n\n- 그림 설명(prompt): {request['args'].get('prompt')}\n- 파일 이름(filename): {request['args'].get('filename')}")
    left, right = st.columns(2)
    if left.button("승인", type="primary", use_container_width=True):
        with st.spinner("Codex 로 이미지를 만드는 중입니다(30초 안팎)"):
            # 승인 결정을 넣어 멈춘 곳에서 이어 갑니다. generate_image 가 Codex 로 이미지를 만들어 outputs/ 에 저장합니다
            add_reply(*run_async(send(decide("approve"), st.session_state.thread_id)))
        st.rerun()
    if right.button("거절", use_container_width=True):
        with st.spinner("거절을 전하고 있습니다"):
            # 거절 결정을 넣어 이어 갑니다. Codex 를 부르지 않고 REJECTED 문장이 도구 결과가 되어, 모델이 이 요청을 끝내는 답을 합니다
            add_reply(*run_async(send(decide("reject"), st.session_state.thread_id)))
        st.rerun()

# 새 요청 입력: 같은 thread_id 로 보내므로 "방금 그림을 저녁 분위기로 바꿔 줘" 처럼 이어 말할 수 있습니다
text = st.chat_input("예: 포트폴리오 첫 화면에 쓸 밝은 일러스트를 만들어 줘",
                     disabled=bool(st.session_state.pending))  # 승인을 기다리는 동안은 입력을 막습니다
if text:
    st.session_state.history.append({"role": "user", "text": text, "images": []})
    with st.chat_message("user"):
        st.markdown(text)
    with st.spinner("그림 설명을 정하고 있습니다"):
        # 요청을 사람 메시지로 넣습니다. 모델이 generate_image 의 그림 설명과 파일 이름을 정하고, 실행 앞에서 멈춥니다
        add_reply(*run_async(send({"messages": [HumanMessage(text)]}, st.session_state.thread_id)))
    st.rerun()
