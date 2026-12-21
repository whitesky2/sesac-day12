"""Streamlit 대화 화면 기본 예시: Solar 가 미니 비서로 대화합니다. 5단계에서 답을 만드는 자리에 4단계 그래프를 연결하고, 승인과 거절 버튼을 둡니다.

이 폴더에서 실행합니다: uv run python -m streamlit run streamlit_app.py
"""

import os
import asyncio
import time
import uuid
from pathlib import Path

import aiosqlite
import streamlit as st
from dotenv import dotenv_values
from langchain_core.messages import HumanMessage
from langchain_upstage import ChatUpstage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from assistant_graph import assistant_runtime

HERE = Path(__file__).resolve().parent  # 이 과제 폴더. 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다


def load_env():
    """이 폴더에서 위로 올라가며 .env 와 pyproject.toml 이 함께 있는 저장소 맨 위 폴더를 찾아 그 .env 를 환경 변수로 둡니다. 없으면 가장 가까운 위쪽 .env 를 읽습니다."""
    folders = [HERE, *HERE.parents]  # 이 폴더부터 맨 위 폴더까지
    tops = [folder for folder in folders if (folder / ".env").is_file() and (folder / "pyproject.toml").is_file()]  # 저장소 맨 위
    nearest = [folder for folder in folders if (folder / ".env").is_file()]  # 맨 위를 못 찾으면 가장 가까운 위쪽 .env
    for folder in (tops or nearest)[:1]:  # 찾은 폴더 하나의 .env 만 읽습니다
        for key, value in dotenv_values(folder / ".env").items():  # 키 이름과 값(UPSTAGE_API_KEY 등)
            if value:  # 빈 값은 쓰지 않습니다
                os.environ[key] = value


load_env()

SYSTEM_PROMPT = "너는 스터디 디스코드 서버와 내 할 일을 돕는 미니 비서다. 한국어 두세 문장으로 답한다."


@st.cache_resource  # 앱이 켜져 있는 동안 한 번만 실행해 모델을 다시 만들지 않습니다
def load_llm():
    """대화에 쓸 Solar 모델을 만듭니다."""
    return ChatUpstage(model="solar-mini-4-5",                # 답을 만들 채팅 모델 이름
                       base_url="https://api.upstage.ai/v1")  # 수업에서 쓰는 주소


async def run_graph(graph_input, thread_id):
    """연결을 열고 질문 또는 승인 결정을 처리한 뒤 소요 시간을 돌려줍니다."""
    start = time.perf_counter()
    async with aiosqlite.connect(HERE / "checkpoint.db") as conn:
        async with assistant_runtime(AsyncSqliteSaver(conn)) as (graph, _):
            prepared = time.perf_counter()
            result = await graph.ainvoke(
                graph_input,
                {"configurable": {"thread_id": thread_id}, "recursion_limit": 40},
            )
            finished = time.perf_counter()
    return result, prepared - start, finished - prepared


def apply_result(result, prepare_time, execution_time):
    """그래프 결과를 대화 기록 또는 승인 대기 상태에 반영합니다."""
    st.session_state.timings = (prepare_time, execution_time)
    interrupts = result.get("__interrupt__", ())
    if interrupts:
        requests = [request for item in interrupts for request in item.value["action_requests"]]
        st.session_state.pending = requests
    else:
        st.session_state.pending = []
        answer = result["messages"][-1].content
        st.session_state.messages.append({"role": "assistant", "content": answer})


st.set_page_config(page_title="디스코드 미니 비서",          # 브라우저 탭에 보이는 제목
                   page_icon=":material/forum:")          # 브라우저 탭에 보이는 아이콘
st.title("디스코드 미니 비서")  # 화면 맨 위 제목
st.caption("할 일과 일정, 디스코드 채널을 돕는 비서입니다.")

if not os.getenv("UPSTAGE_API_KEY"):  # 값을 화면에 보이지 않고 있는지만 확인합니다
    st.warning("저장소 맨 위 .env 에 UPSTAGE_API_KEY 를 적고 앱을 다시 켭니다.")
    st.stop()
later = [name for name in ("TIMELY_API_KEY", "DATA_GO_KR_KEY", "YOUTUBE_API_KEY", "DISCORD_TOKEN", "DISCORD_ALERT_CHANNEL_ID") if not os.getenv(name)]  # 그래프와 MCP 서버를 연결하면 쓰는 키
if later:
    st.info(f"저장소 맨 위 .env 에 아직 {', '.join(later)} 가 없습니다. 준비 절과 2단계를 마치면 적습니다.")

# TODO 5단계: 사이드바(st.sidebar)에 "새 대화" 버튼을 둡니다
if "thread_id" not in st.session_state:
    st.session_state.thread_id = uuid.uuid4().hex
if "pending" not in st.session_state:
    st.session_state.pending = []
if "timings" not in st.session_state:
    st.session_state.timings = None
if st.sidebar.button("새 대화"):
    st.session_state.thread_id = uuid.uuid4().hex
    st.session_state.messages = []
    st.session_state.pending = []
    st.session_state.timings = None
    st.rerun()

if "messages" not in st.session_state:  # 처음 열 때만 빈 대화 기록을 만듭니다
    st.session_state.messages = []  # 대화 기록. role 은 user 또는 assistant 입니다

with st.chat_message("assistant"):  # 말풍선을 쓰는 쪽. assistant 는 비서, user 는 나입니다
    st.markdown("할 일과 일정, 디스코드 채널에 대해 말로 부탁합니다.")

for message in st.session_state.messages:  # 화면이 다시 그려질 때 지난 대화를 다시 보입니다
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# TODO 5단계: 그래프가 승인 후 실행 도구 앞에서 멈추면 도구 이름과 인자, 승인과 거절 버튼을 보이고 누른 결정으로 이어 갑니다
if st.session_state.timings:
    prepare_time, execution_time = st.session_state.timings
    st.caption(f"연결·준비 {prepare_time:.2f}초 · 그래프 실행 {execution_time:.2f}초")

if st.session_state.pending:
    st.warning("다음 도구 실행에 승인이 필요합니다.")
    for request in st.session_state.pending:
        st.write(request["name"])
        st.json(request["args"])
    approve_col, reject_col = st.columns(2)
    approved = approve_col.button("승인")
    rejected = reject_col.button("거절")
    if approved or rejected:
        choice = "approve" if approved else "reject"
        decisions = [{"type": choice} for _ in st.session_state.pending]
        try:
            with st.spinner("요청을 이어서 처리하고 있습니다"):
                result, prepare_time, execution_time = asyncio.run(
                    run_graph(Command(resume={"decisions": decisions}), st.session_state.thread_id)
                )
            apply_result(result, prepare_time, execution_time)
            st.rerun()
        except Exception:
            st.error("요청을 이어가지 못했습니다. 실행 결과를 확인한 뒤 다시 시도해 주세요.")

question = st.chat_input("예: 오늘 할 일 추천해 줘", disabled=bool(st.session_state.pending))  # 입력 칸에 흐리게 보이는 안내 글
if question:
    st.session_state.messages.append({"role": "user", "content": question})  # 내 말을 대화 기록에 더합니다
    try:
        with st.spinner("답을 만들고 있습니다"):  # 답을 기다리는 동안 도는 표시
            result, prepare_time, execution_time = asyncio.run(
                run_graph({"messages": [HumanMessage(content=question)]}, st.session_state.thread_id)
            )
        apply_result(result, prepare_time, execution_time)
        st.rerun()
    except Exception:
        st.error("요청을 처리하지 못했습니다. 실행 결과를 확인한 뒤 다시 시도해 주세요.")
