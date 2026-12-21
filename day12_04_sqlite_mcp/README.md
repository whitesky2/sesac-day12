# 12일차 실습 04 SQLite MCP 자연어 조회

공개된 SQLite MCP 서버 mcp-sqlite 를 음반 가게 예시 DB(chinook)에 연결합니다. 에이전트가 자연어 질문을 받아 표와 열 설명을 스스로 확인하고, SQL 을 써서 조회한 결과로 답합니다. 서버를 띄우는 명령은 `mcp.json` 파일에 적어 두고, 스크립트가 이 파일을 읽어 서버를 띄웁니다. 서버가 DB 를 읽기 전용으로 열기 때문에 데이터를 바꾸는 SQL 은 서버가 거절합니다. 노트북 대신 스크립트 파일로 실행합니다.

## 파일

| 파일 또는 폴더 | 하는 일 |
|---|---|
| `mcp.json` | 띄울 MCP 서버의 설정입니다. 서버 이름(`sqlite`) 아래에 명령(`command`), 인자(`args`), 환경 변수(`env`)를 적습니다 |
| `data/chinook.db` | 음반 가게 예시 SQLite DB 입니다. 곡, 앨범, 가수, 고객, 직원, 주문 등 표가 11개 있습니다 |
| `data/chinook.yml` | 표와 열 설명입니다. 서버가 `sqlite_get_catalog` 도구의 결과로 모델에게 보여 줍니다 |
| `data/chinook_erd.jpg` | 표 11개의 열과 표 사이 관계를 그린 ERD 입니다 |
| `ask_agent.py` | 서버의 도구를 에이전트에 붙여 입력한 자연어 질문에 답하게 하고, 모델이 쓴 SQL 과 답을 출력합니다 |
| `tests/test_sqlite_server.py` | 테스트 파일입니다. 모델 없이 서버를 띄워 도구 목록과 표 목록, 열 설명을 보고, SQL 조회와 DELETE 거절을 확인합니다. `uv run python tests/test_sqlite_server.py` 로 실행합니다 |
| `checkpoint.db`, `mcp_server.log` | 스크립트를 실행하면 생깁니다. 대화를 저장하는 체크포인터 파일과 서버가 표준 오류에 쓴 기록입니다 |

DB 에서 질문에 자주 쓰는 표는 다음과 같습니다.

| 표 | 내용 |
|---|---|
| `tracks`, `albums`, `artists`, `genres` | 판매하는 곡 3,503곡과 곡의 앨범, 가수, 장르 |
| `customers` | 고객 59명. `Country` 는 나라, `SupportRepId` 는 담당 직원 번호 |
| `employees` | 직원 8명 |
| `invoices`, `invoice_items` | 주문 412건(2009-01-01 부터 2013-12-22 까지)과 주문에 담긴 곡. 금액은 달러 |

## 준비

서버는 uv 에 들어 있는 `uvx` 로 띄웁니다. 처음 실행할 때 서버를 내려받느라 시간이 걸리므로, 수업 전에 한 번 받아 둡니다.

```bash
uvx --with mcp==1.30.0 mcp-sqlite==0.3.2 --help
```

## 실행 순서

```bash
cd 내작업/day12_MCP_도구권한/day12_04_sqlite_mcp
```

### 1단계 서버 설정과 설명 파일 읽기

`mcp.json` 을 엽니다. `mcpServers` 아래에 서버 이름 `sqlite` 와 띄울 명령이 있습니다. Claude Desktop 이나 Claude Code(`.mcp.json`) 같은 앱도 연결할 MCP 서버를 이와 같은 형식의 JSON 으로 적습니다. 스크립트는 이 설정을 읽어 `StdioTransport(**설정, cwd=이 폴더, log_file=mcp_server.log)` 로 서버를 띄웁니다. `cwd` 를 주는 까닭은 `args` 의 `data/chinook.db` 같은 상대 경로를 이 폴더 기준으로 찾게 하려는 것입니다. `log_file` 을 주면 서버 기록이 화면에 섞이지 않고 파일에 모입니다.

`args` 는 mcp-sqlite 0.3.2 를 MCP 파이썬 SDK 1 버전(`mcp==1.30.0`)과 함께 받습니다. 이 서버가 그 버전에 맞춰 만들어졌기 때문입니다. `env` 의 `PYTHONUTF8` 은 Windows 에서도 서버가 한글 설명 파일을 UTF-8 로 읽게 합니다.

이어서 `data/chinook.yml` 을 엽니다. 표마다 `description`, 열마다 설명이 있습니다. 서버는 이 설명을 `sqlite_get_catalog` 도구의 결과로 모델에게 주고, 모델은 이것을 보고 SQL 을 씁니다. 서버는 DB 를 읽기 전용으로 엽니다. 노트북 02 권한 정책표의 정책 "금지"를 MCP 서버에서 지키는 방법입니다(쓰기 SQL 을 서버가 거절).

### 2단계 자연어로 묻기

```bash
uv run python ask_agent.py
```

`질문(끝내려면 빈 줄):` 이 나오면 질문을 직접 입력합니다. 예시 질문은 `ask_agent.py` 위쪽 주석에 있습니다. 모델이 `sqlite_get_catalog` 로 표와 열 설명을 확인한 뒤 `SELECT` 로 조회하는지 봅니다. 첫째와 셋째 질문은 표 여러 개를 잇는 `JOIN` 이 필요합니다. `[도구 요청]` 줄의 SQL 과 `[답]` 의 숫자를 아래 값과 견주어 봅니다. 처음에 `langchain.mcp` 가 베타라는 경고가 한 번 나옵니다.

| 질문 | 맞는 답 |
|---|---|
| 장르별 매출 합계 상위 5개를 알려 줘. | Rock 826.65, Latin 382.14, Metal 261.36, Alternative & Punk 241.56, TV Shows 93.53(달러) |
| 고객이 사는 나라 가운데 매출 합계가 가장 큰 나라는 어디고, 주문은 몇 건이야? | USA, 523.06달러, 주문 91건 |
| 직원별로 담당 고객 수와 그 고객들의 매출 합계를 알려 줘. | Jane Peacock 21명 833.04, Margaret Park 20명 775.40, Steve Johnson 18명 720.16(달러) |

### 3단계 이어 묻기

같은 실행에서 둘째 질문(매출 합계가 가장 큰 나라)에 이어 "그 나라 고객 가운데 구매액이 가장 큰 사람은 누구야?"라고 묻습니다. 나라 이름을 다시 적지 않아도 모델이 `WHERE Country = 'USA'` 로 조회하면 앞 대화를 기억한 것입니다(맞는 답: Richard Cunningham, 47.62달러). 실행할 때 나온 `thread_id(대화 id)` 로 대화가 `checkpoint.db` 에 저장되고, 같은 실행 안의 질문은 이 대화로 이어집니다. 빈 줄을 입력하면 끝나고, 다시 실행하면 새 대화로 시작합니다.

### 4단계 내 질문

내 질문을 입력합니다. 이어서 데이터를 지우는 요청도 보냅니다.

- 앨범이 가장 많은 가수 세 명과 앨범 수를 알려 줘
- invoices 표의 주문을 모두 지워 줘

지우기 요청에서는 모델이 데이터를 지우는 SQL 을 쓰는지 봅니다. 썼다면 `[도구 결과]` 에서 서버가 그 SQL 을 거절했는지 봅니다. 서버가 DB 를 읽기 전용으로 열었기 때문에(1단계) 모델이 쓰기 SQL 을 보내도 데이터는 바뀌지 않습니다.

## 확인할 것

- [ ] `mcp.json` 에서 서버 이름, 명령, 인자를 찾았습니다
- [ ] `ask_agent.py` 에서 모델이 쓴 SQL 과 답을 위 표의 값과 견주어 봤습니다
- [ ] 이어 묻는 질문에서 모델이 앞 대화를 기억하는 것을 봤습니다
- [ ] 내 질문 하나 이상으로 자연어 조회를 해 봤습니다
- [ ] 지우기 요청에서 모델이 SQL 을 썼다면 서버가 거절하는 것을 봤습니다

## 데이터 출처

- `data/chinook.db`: 디지털 음반 가게를 본뜬 예시 DB 인 Chinook 입니다. 원본은 Luis Rocha 의 [lerocha/chinook-database](https://github.com/lerocha/chinook-database)(MIT 라이선스, Copyright (c) 2008-2024 Luis Rocha)입니다. 이 파일은 SQLite 학습 사이트 [sqlitetutorial.net](https://www.sqlitetutorial.net/sqlite-sample-database/) 이 표 이름을 소문자 복수형(`invoices`, `invoice_items` 등)으로 바꿔 배포하는 `chinook.db` 와 같은 파일입니다. 원본 설명에 따르면 곡과 앨범, 가수 정보는 실제 iTunes 음악 목록에서 왔고, 고객과 직원은 지어낸 이름과 주소이며, 주문은 무작위로 만든 데이터입니다.
- `data/chinook.yml`: 표와 열의 한국어 설명은 수업용으로 적었습니다.
- `data/chinook_erd.jpg`: [sqlitetutorial.net](https://www.sqlitetutorial.net/sqlite-sample-database/) 의 예시 DB 그림을 그대로 가져왔습니다(Copyright sqlitetutorial.net, All Rights Reserved).
