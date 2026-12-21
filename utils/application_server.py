"""지원 현황 MCP 서버입니다. 노트북(utils/application_graph.py 의 load_application_tools)과 Codex 가 이 파일을 하위 프로그램으로 띄워 stdio 로 연결합니다.

실행: python utils/application_server.py <지원 현황 파일>
- 조회 도구 둘(list_applications, get_application)과 쓰기 도구 하나(add_application)를 제공합니다.
- 지원 현황 한 건의 키: posting_number, company, role, deadline(YYYY-MM-DD 또는 null), status
- status 값은 지원 예정, 서류 제출, 면접, 합격, 불합격 가운데 하나이고, 새로 등록하면 지원 예정입니다.
"""

import json
import sys
from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("applications")  # 서버 이름입니다. 연결하면 클라이언트가 이 이름을 받습니다
APPLICATIONS_PATH = Path(sys.argv[1])  # 실행 명령의 첫 인자로 받은 지원 현황 파일입니다


def read_applications():
    """지원 현황 파일을 읽어 리스트로 돌려줍니다."""
    return json.loads(APPLICATIONS_PATH.read_text(encoding="utf-8"))


def save_applications(items):
    """지원 현황 리스트를 파일에 저장합니다."""
    APPLICATIONS_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@mcp.tool(annotations={"readOnlyHint": True})  # 읽기 전용 표시: 환경을 바꾸지 않는다는 힌트입니다
def list_applications() -> str:
    """내 지원 현황 전체 목록을 돌려줍니다."""
    return json.dumps(read_applications(), ensure_ascii=False, indent=2)


@mcp.tool(annotations={"readOnlyHint": True})
def get_application(posting_number: int) -> str:
    """공고 번호로 지원 현황 한 건을 돌려줍니다."""
    for item in read_applications():
        if item["posting_number"] == posting_number:
            return json.dumps(item, ensure_ascii=False, indent=2)
    return f"공고 {posting_number}번은 지원 현황에 없습니다."


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False})  # 쓰기 도구: 파일을 바꾸지만 있던 기록을 지우지는 않습니다
def add_application(posting_number: int, company: str, role: str, deadline: str | None = None) -> str:
    """지원할 공고 한 건을 지원 현황에 지원 예정으로 등록합니다."""
    items = read_applications()
    for item in items:
        if item["posting_number"] == posting_number:
            return f"공고 {posting_number}번은 이미 지원 현황에 있습니다."  # 같은 번호는 저장하지 않습니다
    items.append({"posting_number": posting_number, "company": company, "role": role, "deadline": deadline, "status": "지원 예정"})
    save_applications(items)
    return f"공고 {posting_number}번을 지원 예정으로 등록했습니다."


if __name__ == "__main__":
    mcp.run()  # stdio 로 실행합니다(표준 입력으로 요청을 받고 표준 출력으로 답합니다)
