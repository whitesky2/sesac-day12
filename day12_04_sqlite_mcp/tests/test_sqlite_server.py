# 실행: 이 실습 폴더에서 uv run python tests/test_sqlite_server.py
"""테스트 파일: 모델 없이 mcp.json 의 sqlite 서버(mcp-sqlite)를 띄워 도구 목록을 보고, 표 목록과 열 설명, SQL 조회를 직접 불러 보고 DELETE 가 거절되는지 확인합니다.
"""

import asyncio
import html
import json
import re
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

HERE = Path(__file__).resolve().parent.parent  # 이 실습 폴더(tests 의 한 단계 위). 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
LOG_FILE = HERE / "mcp_server.log"  # 서버가 표준 오류에 쓰는 기록을 모으는 파일
CALLS = [  # 차례로 직접 불러 볼 도구와 인자
    ("sqlite_get_catalog", {}),  # 표 목록과 표마다 열 설명을 돌려주는 도구. 인자가 없습니다
    # sqlite_execute 는 SQL 문 하나를 실행하는 도구입니다. sql: 곡 수가 많은 장르 3개를 구하는 SELECT 문
    ("sqlite_execute", {"sql": "SELECT g.Name AS genre, COUNT(*) AS tracks FROM tracks t JOIN genres g ON g.GenreId = t.GenreId "
                               "GROUP BY g.Name ORDER BY tracks DESC LIMIT 3"}),
    ("sqlite_execute", {"sql": "DELETE FROM invoices"}),  # sql: invoices 표의 행을 모두 지우는 DELETE 문. 서버가 DB 를 읽기 전용으로 열어 거절해야 합니다
]


def server_transport(name):
    """mcp.json 에 적은 서버 설정으로 stdio 연결을 만듭니다."""
    servers = json.loads((HERE / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]  # 서버 이름 -> command, args, env
    return StdioTransport(**servers[name],  # command, args, env 를 같은 이름의 인자로 넘깁니다
                          cwd=str(HERE),  # args 의 상대 경로(data/chinook.db)를 이 폴더 기준으로 찾습니다
                          log_file=LOG_FILE)  # 서버가 표준 오류에 쓰는 기록을 화면 대신 이 파일에 모읍니다


def html_rows(text):
    """mcp-sqlite 가 돌려준 HTML 표 글을 "값 | 값" 꼴의 줄 리스트로 바꿉니다."""
    rows = re.findall(r"<tr>(.*?)</tr>", text, re.S)  # 표의 한 줄
    return [" | ".join(html.unescape(cell) for cell in re.findall(r"<t[hd]>(.*?)</t[hd]>", row, re.S)) for row in rows]


def short_result(text):
    """도구 결과 글을 읽기 쉽게 줄여 돌려줍니다."""
    if text.startswith("{"):  # sqlite_get_catalog: 표마다 설명과 열 설명
        lines = []
        for database in json.loads(text)["databases"].values():
            for table, info in database["tables"].items():
                lines.append(f"표 {table}: {info.get('description', '')}")
                lines += [f"  {column}: {note}" for column, note in info["columns"].items()]
        return "\n".join(lines)
    if text.startswith("<table>"):  # sqlite_execute: 결과 표
        return "\n".join(html_rows(text))
    return text  # 오류 글


async def main():
    """mcp.json 의 sqlite 서버를 띄워 도구 목록을 출력하고 CALLS 의 도구를 차례로 직접 부릅니다."""
    async with Client(server_transport("sqlite"), timeout=300) as client:  # 서버를 띄우고 연결합니다. 처음에는 서버를 내려받느라 시간이 걸립니다
        print("도구 목록")
        for tool in await client.list_tools():
            print(f"- {tool.name}: {tool.description}")
        for name, args in CALLS:
            result = await client.call_tool(name, args,  # CALLS 의 도구를 그 인자로 실행합니다
                                            raise_on_error=False)  # 도구가 오류를 내도(DELETE 거절) 멈추지 않고 오류 글을 결과로 받습니다
            print(f"\n[{name}] {args}")
            print(short_result(result.content[0].text))


asyncio.run(main())
