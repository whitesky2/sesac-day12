# 실행: 이 실습 폴더에서 uv run python tests/test_servers.py
"""테스트 파일: 모델 없이 mcp.json 의 두 서버(db, python)를 ClientGroup 으로 묶어 띄우고, 도구 이름과 표시를 본 뒤 도구를 직접 불러 봅니다.

python 서버(mcp-python-interpreter)는 받은 코드를 이 컴퓨터에서 격리 없이 실행합니다. 마지막 호출로 실습 폴더 밖 파일도 읽히는 것을 확인합니다.
"""

import asyncio
import html
import json
import re
from pathlib import Path

from fastmcp import Client
from fastmcp.client.group import ClientGroup
from fastmcp.client.transports import StdioTransport

HERE = Path(__file__).resolve().parent.parent  # 이 실습 폴더(tests 의 한 단계 위). 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
LOG_FILE = HERE / "mcp_server.log"  # 두 서버가 표준 오류에 쓰는 기록을 모으는 파일
# 나라별 주문 수와 매출 합계를 구해 매출이 큰 나라 3개를 보는 SELECT 문
SQL = "SELECT BillingCountry, COUNT(*) AS orders, ROUND(SUM(Total), 2) AS sales FROM invoices GROUP BY BillingCountry ORDER BY sales DESC LIMIT 3"
HM_CODE = """import pandas as pd
tx = pd.read_csv("data/hm/transactions.csv")
print(tx.groupby("sales_channel_id")["price"].agg(["count", "mean", "median"]).round(4))
"""  # H&M 거래 CSV 를 읽어 판매 채널별 거래 수, 평균 가격, 가격 중앙값을 구하는 코드
OUTSIDE_CODE = """from pathlib import Path
outside = Path.cwd().parent  # 실습 폴더 바로 위 폴더(실습 폴더 밖)
print("실습 폴더 밖 목록:", sorted(path.name for path in outside.iterdir())[:5])
env_files = [folder / ".env" for folder in Path.cwd().parents if (folder / ".env").is_file()]
if env_files:
    lines = env_files[0].read_text(encoding="utf-8", errors="replace").splitlines()  # 키가 적힌 파일도 열립니다
    print(".env 를 열었습니다:", env_files[0], len(lines), "줄(내용은 출력하지 않습니다)")
"""  # 실습 폴더 밖의 목록을 보고, 위쪽 폴더에 .env 가 있으면 열어 줄 수만 세는 코드
CALLS = [  # 차례로 직접 불러 볼 도구(바뀐 이름)와 인자
    ("db_sqlite_execute", {"sql": SQL}),  # db 서버의 SQL 실행 도구. sql: 실행할 SELECT 문
    ("python_run_python_code", {"code": HM_CODE,                 # python 서버의 코드 실행 도구. code: 실행할 파이썬 코드
                                "execution_mode": "subprocess",  # 새 파이썬 프로세스에서 실행합니다
                                "timeout": 60}),                 # 60초 안에 끝나지 않으면 멈춥니다
    ("python_run_python_code", {"code": OUTSIDE_CODE,            # 실습 폴더 밖을 읽어 보는 코드
                                "execution_mode": "subprocess",
                                "timeout": 60}),
]


def server_transport(name):
    """mcp.json 에 적은 서버 설정으로 stdio 연결을 만듭니다."""
    servers = json.loads((HERE / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]  # 서버 이름 -> command, args, env
    return StdioTransport(**servers[name],  # command, args, env 를 같은 이름의 인자로 넘깁니다
                          cwd=str(HERE),  # args 의 상대 경로(data/chinook.db, --dir 의 .)를 이 폴더 기준으로 찾습니다
                          log_file=LOG_FILE)  # 서버가 표준 오류에 쓰는 기록을 화면 대신 이 파일에 모읍니다


def html_rows(text):
    """mcp-sqlite 가 돌려준 HTML 표 글을 "값 | 값" 꼴의 줄 리스트로 바꿉니다."""
    rows = re.findall(r"<tr>(.*?)</tr>", text, re.S)  # 표의 한 줄
    return [" | ".join(html.unescape(cell) for cell in re.findall(r"<t[hd]>(.*?)</t[hd]>", row, re.S)) for row in rows]


async def main():
    """두 서버를 묶어 도구 이름과 표시를 출력하고, CALLS 의 도구를 차례로 직접 부릅니다."""
    group = ClientGroup({"db": Client(server_transport("db"), timeout=300),  # 서버 이름 db: 도구 이름 앞에 db_ 가 붙습니다
                         "python": Client(server_transport("python"), timeout=300)})  # 서버 이름 python: 앞에 python_ 이 붙습니다
    async with group:  # 두 서버를 함께 띄우고 연결합니다. 처음에는 서버를 내려받느라 시간이 걸립니다
        tools = await group.list_tools()  # 이름이 "서버이름_도구이름" 으로 바뀐 도구 목록
        print("묶은 도구", len(tools), "개")
        for tool in tools:
            hint = tool.annotations.readOnlyHint if tool.annotations else None  # 서버가 단 읽기 전용 표시(없으면 None)
            print(f"- {tool.name}: 읽기 전용 표시 {hint}")
        for name, args in CALLS:
            result = await group.call_tool(name,  # 바뀐 이름(예: db_sqlite_execute). ClientGroup 이 원래 서버의 원래 이름(sqlite_execute)으로 보냅니다
                                           args,  # CALLS 의 인자(sql, 또는 code, execution_mode, timeout)
                                           raise_on_error=False)  # 도구가 오류를 내도 멈추지 않고 오류 글을 결과로 받습니다
            text = result.content[0].text
            print(f"\n[{name}]")
            print("\n".join(html_rows(text)) if text.startswith("<table>") else text.strip())


asyncio.run(main())
