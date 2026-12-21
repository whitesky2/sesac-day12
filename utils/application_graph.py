"""노트북이 가져와 씁니다. 이 파일은 고치지 않습니다.

12일차 제공 모듈: 11일차 커리어 메이트 그래프에 "지원 현황" 노드를 더한 그래프와, 지원 현황 MCP 서버에 연결하는 함수입니다.

노드 이름표: classify_question, research_company, ask_posting, practice_interview, write_response, check_applications.
- 분류 노드는 11일차처럼 Jev 선택지 질문(Choice)으로 고르고, 선택지에 "지원 현황"을 더했습니다.
- 라우팅 함수는 11일차 utils/question_router.py 에 지원 현황 유형 하나를 더했고, 마지막 유형(면접 연습)은 함수 끝 return 으로 돌려줍니다. 분류 노드에서 END 로 가는 경로는 없습니다.
- 지원 현황 노드는 안에 MCP 도구를 가진 에이전트(create_agent)를 두고 ainvoke 로 부릅니다. 쓰기 도구(add_application)는 HumanInTheLoopMiddleware 가 실행 앞에서 멈추고(interrupt), 사람이 Command(resume=...) 로 승인하거나 거절하면 이어 갑니다.
- 멈춘 상태를 저장해야 이어 갈 수 있으므로 그래프는 체크포인터(AsyncSqliteSaver)와 함께 compile 합니다.
- 모듈을 가져올 때 저장소 맨 위 .env 의 UPSTAGE_API_KEY 와 TIMELY_API_KEY 가 필요합니다(utils/router_graph.py 가 읽습니다).
"""

import sys
from pathlib import Path
from typing import Annotated, TypedDict

from fastmcp.client.transports import StdioTransport
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain.mcp import MCPAdapter
from langchain_core.messages import HumanMessage
from langchain_typesafe import Choice
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command

from utils.career_graph import AGENT_LIMIT, ask_posting, practice_interview, research_company, write_response
from utils.router_graph import RECURSION_LIMIT, jev, llm

SERVER_FILE = Path(__file__).with_name("application_server.py")  # 지원 현황 MCP 서버 파일(이 파일과 같은 utils 폴더)
LOG_FILE = Path("mcp_server.log")  # MCP 서버가 표준 오류에 쓰는 기록을 모으는 파일입니다
CLASSIFY_PROMPT = "취업 준비 도우미에게 한 이번 말의 질문 유형은 무엇인가? 기업 조사, 공고 문의, 면접 연습, 지원 현황 가운데 하나로 고릅니다. 내 지원 현황을 보거나 지원할 공고를 등록해 달라는 말은 지원 현황이고, 공고의 마감일이나 D-day 를 묻는 말은 공고 문의입니다. 질문이 앞 대화에 이어지는 말(면접관 질문에 대한 대답, \"그럼 2번은?\" 같은 말)이면 앞 질문의 유형을 고르고, 새 요청이면 그 요청의 유형을 고릅니다."
APPLICATION_PROMPT = """역할: 내 지원 현황을 조회하고 등록하는 도우미입니다.
도구 사용: 전체 목록은 list_applications, 공고 한 건은 get_application, 지원 등록은 add_application 으로 합니다.
등록할 때 공고 번호, 기업, 직무, 마감일은 질문 문장에서 읽고, 마감일이 없으면 deadline 을 비웁니다. 등록이 거절되면 등록하지 않았다고 답합니다.
목록은 한 줄에 한 건씩 "공고 번호 | 기업 | 직무 | 마감일 | 상태" 꼴로 씁니다."""
READ_TOOLS = ["list_applications", "get_application"]  # 조회 도구 이름: 묻지 않고 실행합니다
WRITE_TOOLS = ["add_application"]  # 쓰기 도구 이름: 실행 앞에서 멈추고 사람의 승인을 받습니다
APPROVAL_NOTE = "지원 현황 파일을 바꾸는 도구라 실행 전에 승인이 필요합니다"  # 멈출 때 사람에게 보여 주는 안내의 앞 문장
REJECTED = "사용자가 승인하지 않아 실행하지 않았습니다."  # 거절할 때 도구 결과 자리에 넣는 문장
QUESTION_TYPE = {"question_type": Choice(instructions=CLASSIFY_PROMPT,  # Jev 에 보낼 선택지 질문(6일차 Choice)
                                         criteria={"기업 조사": "기업의 공시나 사업보고서 내용을 묻는 질문",
                                                   "공고 문의": "공고의 마감일이나 D-day 를 묻는 질문",
                                                   "면접 연습": "면접을 시작해 달라는 말이나 면접관 질문에 대한 대답",
                                                   "지원 현황": "내 지원 현황을 보거나 지원할 공고를 등록해 달라는 말"})}


class State(TypedDict):
    """지원 현황 노드를 더한 커리어 메이트 그래프의 State 입니다. 대화 메시지와 분류 노드가 고른 질문 유형을 담습니다."""

    messages: Annotated[list, add_messages]  # 노드가 돌려준 메시지를 앞 메시지 뒤에 붙입니다(쌓임)
    question_type: str | None  # 분류 노드가 고른 질문 유형(기업 조사, 공고 문의, 면접 연습, 지원 현황)


def classify_question(state):
    """앞 질문의 유형과 마지막 질문을 Jev 에 보내 질문 유형을 골라 상태의 question_type 에 넣습니다."""
    text = f"앞 질문의 유형: {state.get('question_type')}\n이번 말: {state['messages'][-1].content}"  # 첫 질문이면 앞 유형은 None 입니다
    result = jev.invoke({"state": text, "questions": QUESTION_TYPE})  # 선택지 가운데 하나와 선택지마다의 확률이 옵니다
    return {"question_type": result.choices["question_type"].choice}


def route_by_type(state):
    """질문 유형을 보고 다음 노드 이름을 돌려줍니다."""
    if state["question_type"] == "기업 조사":
        return "research_company"
    if state["question_type"] == "공고 문의":
        return "ask_posting"
    if state["question_type"] == "지원 현황":
        return "check_applications"
    return "practice_interview"  # 면접 연습: Jev 는 네 선택지 가운데 하나를 고르므로 남은 유형입니다


async def load_application_tools(path):
    """지원 현황 파일 경로 path 로 지원 현황 MCP 서버를 띄우고 도구 목록을 돌려줍니다."""
    transport = StdioTransport(command=sys.executable,  # 지금 커널의 파이썬으로 서버를 띄웁니다
                               args=[str(SERVER_FILE), str(path)],  # 서버 파일과 지원 현황 파일
                               log_file=LOG_FILE)
    return await MCPAdapter(transport).list_tools()


def tool_text(content):
    """도구 결과(글 또는 글 정보 리스트)에서 글만 꺼내 하나로 이어 돌려줍니다."""
    if isinstance(content, str):
        return content
    return "\n".join(part["text"] for part in content if part.get("type") == "text")


def approval_middleware():
    """쓰기 도구(WRITE_TOOLS) 앞에서 멈추고 승인이나 거절을 받는 HumanInTheLoopMiddleware 를 만듭니다."""
    interrupt_on = {name: {"allowed_decisions": ["approve", "reject"]} for name in WRITE_TOOLS}  # 조회 도구는 적지 않아 멈추지 않습니다
    return HumanInTheLoopMiddleware(interrupt_on=interrupt_on, description_prefix=APPROVAL_NOTE)


def approve():
    """승인 결정: 멈춘 그래프에 넣으면 멈춘 쓰기 도구를 실행합니다."""
    return Command(resume={"decisions": [{"type": "approve"}]})  # resume: 멈춘 그래프에 넘길 사람의 답. decisions: 멈춘 도구 요청마다 결정 하나씩(요청 차례대로, 승인 미들웨어 기본 방식의 꼴)


def reject():
    """거절 결정: 멈춘 그래프에 넣으면 쓰기 도구를 실행하지 않고 REJECTED 문장을 도구 결과로 돌려줍니다."""
    return Command(resume={"decisions": [{"type": "reject", "message": REJECTED}]})  # type 은 승인(approve)이나 거절(reject), message 는 거절할 때 도구 결과 자리에 넣을 문장


async def show_tool_messages(graph, thread_id):
    """그 대화의 마지막 질문 뒤에 쌓인 도구 결과를 도구 이름과 함께 한 줄씩 출력합니다."""
    saved = await graph.aget_state({"configurable": {"thread_id": thread_id}})
    results = []
    for message in saved.values["messages"]:
        if message.type == "human":
            results = []  # 새 질문이 나오면 앞 질문의 도구 결과를 비웁니다
        if message.type == "tool":
            results.append(message)
    for message in results:
        print(f"도구 결과({message.name}): {tool_text(message.content)}")


async def ask_graph_async(graph, text, thread_id):
    """질문 하나(글) 또는 승인 결정(Command)을 그래프에 넣고 지난 노드, 호출한 도구, 멈춘 쓰기 요청이나 모델의 답을 출력합니다."""
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}  # thread_id(대화 id)와 recursion_limit 을 함께 넘깁니다
    graph_input = {"messages": [HumanMessage(text)]} if isinstance(text, str) else text  # 글이면 질문, Command 면 멈춘 곳에서 이어 갑니다
    visited = []  # 지난 노드 이름을 모읍니다
    called = []  # 모델이 요청한 도구 이름을 모읍니다
    answer = "(답 없음)"
    async for update in graph.astream(graph_input, config, stream_mode="updates"):  # 노드가 끝날 때마다 {노드 이름: 돌려준 값}이 옵니다
        for node, value in update.items():
            if node == "__interrupt__":  # 쓰기 도구 앞에서 멈췄습니다
                for item in value:
                    for request in item.value["action_requests"]:
                        answer = f"(승인 대기) {request['name']} {request['args']}"
                continue
            visited.append(node)
            if value is None:  # 값을 돌려주지 않은 노드는 건너뜁니다
                continue
            for message in value.get("messages", []):  # messages 를 돌려주지 않은 노드(분류 노드)는 빈 리스트입니다
                if message.type == "ai" and message.tool_calls:  # 도구를 요청한 모델의 메시지입니다
                    for call in message.tool_calls:
                        called.append(call["name"])
                elif message.type == "ai":
                    answer = message.content  # 도구 요청이 없는 마지막 모델 메시지가 답입니다
    print("지난 노드:", " -> ".join(visited))
    if called:
        print("호출한 도구:", ", ".join(called))
    else:
        print("호출한 도구: 없음")
    print("모델:", answer)


def show_messages(messages):
    """메시지마다 LangChain 의 pretty_print 로 종류(Human, Ai, Tool), 내용, 도구 요청을 구분선과 함께 출력합니다."""
    for message in messages:
        message.pretty_print()


def show_policy(rows):
    """권한 정책표를 도구, 종류, 정책, 조건 네 열의 표로 출력합니다."""
    columns = ["도구", "종류", "정책", "조건"]
    print(" | ".join(columns))
    for row in rows:
        print(" | ".join(row.get(column, "(빈칸)") for column in columns))  # 키를 적지 않은 칸은 (빈칸), 조건이 "" 이면 빈칸으로 보입니다


def build_career_graph(application_tools, checkpointer):
    """11일차 완성 그래프에 지원 현황 노드(check_applications)를 더해 체크포인터와 함께 컴파일합니다."""
    application_agent = create_agent(llm, application_tools, system_prompt=APPLICATION_PROMPT,
                                     middleware=[approval_middleware()] + AGENT_LIMIT)  # 지원 현황 노드 안의 에이전트

    async def check_applications(state):
        """지원 현황 에이전트가 MCP 도구로 답합니다. 쓰기 도구 앞에서는 멈춥니다. 새로 생긴 메시지만 돌려줍니다."""
        # 지금까지의 대화를 지원 현황 에이전트에 넣습니다. 에이전트가 list_applications, get_application, add_application 가운데 필요한 도구를 부르고, add_application 앞에서는 멈춥니다
        result = await application_agent.ainvoke({"messages": state["messages"]})
        return {"messages": result["messages"][len(state["messages"]):]}  # 도구 요청, 도구 결과, 답

    builder = StateGraph(State)
    builder.add_node("classify_question", classify_question)
    builder.add_node("research_company", research_company)
    builder.add_node("ask_posting", ask_posting)
    builder.add_node("practice_interview", practice_interview)
    builder.add_node("write_response", write_response)
    builder.add_node("check_applications", check_applications)  # 지원 현황 노드(안에 MCP 도구 에이전트)

    builder.add_edge(START, "classify_question")
    builder.add_conditional_edges("classify_question", route_by_type, {"research_company": "research_company", "ask_posting": "ask_posting", "practice_interview": "practice_interview", "check_applications": "check_applications"})
    builder.add_edge("research_company", "write_response")
    builder.add_edge("ask_posting", "write_response")
    builder.add_edge("practice_interview", END)
    builder.add_edge("write_response", END)
    builder.add_edge("check_applications", END)  # 지원 현황 노드는 에이전트의 답으로 끝납니다(도구 결과가 JSON 이라 Response 노드의 근거 표기와 맞지 않음)
    return builder.compile(checkpointer=checkpointer)
