"""FastMCP 로 만드는 간단한 MCP 서버입니다. ask_agent.py 가 mcp.json 의 명령(uv run python career_server.py)으로 이 파일을 하위 프로그램으로 띄워 stdio 로 연결합니다.

도구 둘을 제공합니다.
- count_chars: 자기소개서 글의 글자 수를 공백 포함과 공백 제외로 셉니다(모델은 글자 수를 정확히 세지 못합니다).
- days_until: 마감일까지 남은 날을 D-N 꼴로 계산합니다.
"""

from datetime import date

from fastmcp import FastMCP

mcp = FastMCP("cover-letter")  # 서버 이름입니다. 연결하면 클라이언트가 이 이름을 받습니다


@mcp.tool(annotations={"readOnlyHint": True})  # 읽기 전용 표시: 환경을 바꾸지 않는다는 힌트입니다
def count_chars(text: str, limit: int = 0) -> str:
    """자기소개서 글의 글자 수를 공백 포함과 공백 제외로 셉니다. limit 에 글자 수 제한을 주면 넘는지도 알려 줍니다."""
    with_spaces = len(text)  # 공백과 줄바꿈까지 센 글자 수
    without_spaces = len(text.replace(" ", "").replace("\n", ""))  # 공백과 줄바꿈을 뺀 글자 수
    answer = f"공백 포함 {with_spaces}자, 공백 제외 {without_spaces}자"
    if limit > 0:  # 글자 수 제한을 받았으면 넘는지도 덧붙입니다
        answer += f". 제한 {limit}자를 {'넘습니다' if with_spaces > limit else '넘지 않습니다'}(공백 포함 기준)"
    return answer


# TODO: 마감일(YYYY-MM-DD)까지 오늘부터 남은 날을 "D-N" 꼴로 돌려주는 도구 days_until(deadline: str) -> str 을 만듭니다.
#       count_chars 처럼 @mcp.tool 과 읽기 전용 표시를 붙이고, 모델이 읽을 docstring 을 한 문장으로 적습니다.
#       날짜 꼴이 아니면 오류를 내지 않고 안내 문장을 돌려줍니다(date.fromisoformat 이 ValueError 를 냅니다).
@mcp.tool(annotations={"readOnlyHint": True})  # 읽기 전용 표시: 환경을 바꾸지 않는다는 힌트입니다
def days_until(deadline: str) -> str:
    """마감일(YYYY-MM-DD)까지 오늘부터 남은 날은 D-N 꼴로 돌려줍니다. 마감일이 지났으면 지났다고 알려 줍니다"""

    try:
        end = date.fromisoformat(deadline)  # deadline 문자열을 date 타입으로 변환
    except ValueError:
        return f"{deadline}는 YYYY-MM-DD꼴의 날짜가 아닙니다. 올바른 형식의 날짜를 입력해주세요."
    left = (end - date.today()).days    # 오늘부터 마감일까지 남은 수
    if left < 0:
        return f"{deadline} 마감은 {-left}일 지났습니다."
    return f"{deadline} 마감까지 D-{left}입니다."


if __name__ == "__main__":
    mcp.run()  # stdio 로 실행합니다(표준 입력으로 요청을 받고 표준 출력으로 답합니다)
