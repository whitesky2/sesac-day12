# 12일차 실습 03 FastMCP 서버 만들기

FastMCP 로 도구 둘을 가진 간단한 MCP 서버를 직접 만들고, 이 서버를 에이전트(`create_agent`)에 붙여 모델이 도구를 골라 쓰게 합니다. 노트북 대신 스크립트 파일로 실행합니다. 스크립트는 Windows 와 Mac 에서 같은 방법으로 MCP 서버를 띄웁니다.

| 도구 | 하는 일 |
|---|---|
| `count_chars` | 자기소개서 글의 글자 수를 공백 포함과 공백 제외로 셉니다. 모델은 글자 수를 정확히 세지 못하므로 도구로 셉니다 |
| `days_until` | 마감일까지 남은 날을 D-N 꼴로 계산합니다. 2단계에서 직접 만듭니다 |

## 파일

| 파일 | 하는 일 |
|---|---|
| `career_server.py` | MCP 서버입니다. `@mcp.tool` 을 붙인 함수 하나가 도구 하나가 됩니다 |
| `mcp.json` | 띄울 MCP 서버의 설정입니다. 서버 이름(`career`) 아래에 서버를 띄우는 명령(`command`)과 인자(`args`)를 적습니다 |
| `ask_agent.py` | `mcp.json` 대로 서버를 띄워 도구를 에이전트에 붙이고, 입력한 질문마다 모델이 부른 도구와 답을 출력합니다 |
| `tests/test_career_server.py` | 테스트 파일입니다. 모델 없이 서버를 띄워 도구 목록과 읽기 전용 표시를 보고 도구를 직접 불러 봅니다. `uv run python tests/test_career_server.py` 로 실행합니다 |
| `checkpoint.db`, `mcp_server.log` | 스크립트를 실행하면 생깁니다. 대화를 저장하는 체크포인터 파일과 서버가 표준 오류에 쓴 기록입니다 |

## 실행 순서

VS Code 터미널에서 아래 명령으로 이 폴더로 옮겨 실행합니다. `ask_agent.py` 는 저장소 맨 위 `.env` 의 `UPSTAGE_API_KEY` 를 읽습니다.

```bash
cd 내작업/day12_MCP_도구권한/day12_03_fastmcp_server
```

### 1단계 서버 코드 읽기

`career_server.py` 를 엽니다. 아래 네 곳을 찾습니다.

- `FastMCP("cover-letter")`: 서버 이름입니다. 연결하면 클라이언트가 이 이름을 받습니다
- `@mcp.tool(annotations={"readOnlyHint": True})`: 함수를 도구로 등록하고 읽기 전용 표시를 붙입니다(노트북 02 기초 1)
- 함수의 타입 힌트와 docstring: 도구의 인자 형식과 설명이 되어 모델에게 전달됩니다
- `mcp.run()`: stdio 로 서버를 실행합니다

### 2단계 도구 하나 더 만들기

`career_server.py` 의 TODO 자리에 `days_until(deadline: str) -> str` 도구를 만듭니다. `count_chars` 처럼 `@mcp.tool` 과 읽기 전용 표시를 붙이고, 모델이 읽을 docstring 을 한 문장으로 적습니다. 받은 값이 날짜 꼴이 아니면 오류 대신 안내 문장을 돌려줍니다.

### 3단계 에이전트에 붙여 묻기

2단계를 마친 뒤 실행합니다.

```bash
uv run python ask_agent.py
```

`ask_agent.py` 는 `mcp.json` 의 `career` 서버를 이 폴더에서 `uv run python career_server.py` 로 띄웁니다. 처음 나오는 `붙인 도구:` 줄에 `count_chars` 와 `days_until` 이 함께 보이면 만든 도구가 서버에 들어간 것입니다. 서버 코드에 오류가 있으면 서버가 바로 꺼져 실행이 오류로 멈춥니다. 그때는 `mcp_server.log` 의 끝부분에서 오류 이름과 줄 번호를 찾아 고칩니다. 처음에 `langchain.mcp` 가 베타라는 경고(LangChainBetaWarning)가 한 번 나옵니다.

`질문(끝내려면 빈 줄):` 이 나오면 질문을 직접 입력합니다. 예시 질문은 `ask_agent.py` 위쪽 주석에 있습니다.

- 이 자기소개서 문단이 공백 포함 100자를 넘는지 봐 줘: (내 문단)
- 2026-12-31 에 마감하는 공고는 며칠 남았어?

질문마다 `[도구 요청]`, `[도구 결과]`, `[답]` 줄이 차례로 나옵니다. 글자 수 질문에는 `count_chars` 를, 마감 질문에는 `days_until` 을 부르고 `[도구 결과]` 가 D-N 꼴인지 봅니다.

### 4단계 이어 묻기

같은 실행에서 앞 대화에 이어 "방금 문단은 공백 빼고 몇 자야?"처럼 묻습니다. 문단을 다시 붙이지 않아도 모델이 앞 질문의 문단으로 `count_chars` 를 부르면 앞 대화를 기억한 것입니다. 실행할 때 나온 `thread_id(대화 id)` 로 대화가 `checkpoint.db` 에 저장되고, 같은 실행 안의 질문은 이 대화로 이어집니다. 빈 줄을 입력하면 끝나고, 다시 실행하면 새 대화로 시작합니다.

## 확인할 것

- [ ] `days_until` 을 직접 만들고 `붙인 도구:` 줄에서 도구 둘을 봤습니다
- [ ] `ask_agent.py` 에서 모델이 질문마다 맞는 도구를 부르는 것을 봤습니다
- [ ] 이어 묻는 질문에서 모델이 앞 대화를 기억하는 것을 봤습니다
