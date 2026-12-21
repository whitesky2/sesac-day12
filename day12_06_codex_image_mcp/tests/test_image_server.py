# 실행: 이 실습 폴더에서 uv run python tests/test_image_server.py  (이미지까지 만들려면 끝에 --generate)
"""테스트 파일: 모델 없이 image_server.py 를 띄워 도구 목록과 표시를 보고, 쓸 수 없는 파일 이름으로 도구를 불러 거절되는지 확인합니다.

--generate 를 붙이면 Codex 로 이미지를 한 장 실제로 만듭니다. 30초에서 몇 분이 걸리고 내 ChatGPT 계정의 Codex 사용량을 씁니다.
"""

import asyncio
import sys
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

HERE = Path(__file__).resolve().parent.parent  # 이 실습 폴더(tests 의 한 단계 위). 실행한 위치가 아니라 이 파일 위치를 기준으로 삼습니다
SERVER = HERE / "image_server.py"  # 띄울 서버 파일
LOG_FILE = HERE / "mcp_server.log"  # 서버가 표준 오류에 쓰는 기록을 모으는 파일
BAD_NAME = {"prompt": "파란 하늘",       # 그림 설명
            "filename": "../../secret"}  # 저장할 파일 이름. ../ 가 outputs/ 밖을 가리키므로 서버가 받지 않습니다
SAMPLE = {"prompt": "책상 위 노트북 화면에 막대그래프가 떠 있는 밝은 일러스트, 글자 없음, 가로 4:3",  # 그림 설명: Codex 가 그릴 내용
          "filename": "check-sample"}  # outputs/ 에 저장할 파일 이름(서버가 .png 를 붙입니다)


async def main():
    """서버를 띄워 도구 표시를 출력하고, 쓸 수 없는 파일 이름이 거절되는지 확인합니다. --generate 를 붙이면 이미지도 만듭니다."""
    transport = StdioTransport(command=sys.executable,  # 지금 실행 중인 파이썬(.venv)으로 서버를 띄웁니다
                               args=[str(SERVER)], log_file=LOG_FILE)
    async with Client(transport) as client:  # 서버를 띄우고 연결합니다. 블록을 나오면 서버를 끕니다
        for tool in await client.list_tools():
            notes = tool.annotations
            print(f"- {tool.name}: 읽기 전용 표시 {notes.read_only_hint}, 파괴 표시 {notes.destructive_hint}, "
                  f"외부 서비스 표시 {notes.open_world_hint}, 인자 {list(tool.input_schema['properties'])}")
        # 이미지 생성 도구 generate_image 를 BAD_NAME 인자로 실행합니다. 파일 이름이 규칙에 맞지 않아 서버가 Codex 를 부르기 전에 거절합니다
        result = await client.call_tool("generate_image", BAD_NAME)
        print("\n[쓸 수 없는 파일 이름]\n" + result.content[0].text)
        if "--generate" not in sys.argv:  # 기본은 이미지를 만들지 않습니다(Codex 사용량을 쓰지 않음)
            return
        print("\n[이미지 생성] Codex 로 이미지를 만듭니다. 30초에서 몇 분이 걸립니다...")
        # generate_image 를 SAMPLE 인자로 실행합니다. Codex 가 그림 설명대로 이미지를 만들고 서버가 outputs/check-sample.png 로 저장합니다
        result = await client.call_tool("generate_image", SAMPLE)
        print(result.content[0].text)


asyncio.run(main())
