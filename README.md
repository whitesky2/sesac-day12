# 12일차 MCP 서버 연결과 도구 권한 정책

이 폴더에서 하는 일은 아래와 같습니다.

1. filesystem MCP 서버와 지원 현황 MCP 서버를 연결합니다. 각 서버에서 받은 MCP 도구를 노드 안 `create_agent` 에 넘긴 그래프로 답하고, 앞 대화에 이어 묻습니다.
2. 조회 도구와 쓰기 도구를 나눕니다. 쓰기 도구는 실행 전에 `HumanInTheLoopMiddleware` 로 멈추고, 사람이 `Command` 로 승인하거나 거절합니다.
3. 커리어 메이트에 지원 현황 노드를 더하고, 도구마다 바로 실행, 승인 후 실행, 금지, 조건을 정한 권한 정책표를 코드로 지킵니다.
4. 실습 폴더 넷에서 FastMCP 서버를 직접 만들고, 공개 MCP 서버로 자연어 데이터 조회와 분석을 하고, Codex CLI 로 이미지를 만드는 MCP 서버를 대화 화면에 붙입니다.

실습은 `내작업/`에 복사된 이 폴더에서 합니다. 실습 순서와 과제 안내는 강의 사이트의 "12일차 함께 따라 하기 실습", "12일차 과제형 실습" 문서에 있습니다. API 키와 DB 접속 주소(Connection string)는 저장소 맨 위 `.env` 하나에만 둡니다. 노트북과 과제는 실행한 폴더에서 위로 올라가 그 `.env` 를 읽습니다. 오늘은 `UPSTAGE_API_KEY`, 분류 노드의 Jev 를 부르는 `TIMELY_API_KEY`, `SUPABASE_DB_URL` 을 씁니다. 과제 01 은 `DATA_GO_KR_KEY`, `DISCORD_TOKEN`, `DISCORD_ALERT_CHANNEL_ID` 도 쓰고, 심화에서는 `YOUTUBE_API_KEY` 도 씁니다.

## 파일 안내

| 구분 | 파일 또는 폴더 | 하는 일 |
|---|---|---|
| 함께 따라 하기 실습 | `day12_01_mcp_connect.ipynb` | async 와 await, filesystem MCP 서버 연결과 연결 전 점검을 익히고, MCP 도구를 노드 안 `create_agent` 에 넘긴 그래프로 이어 묻습니다. 도구 이름이 겹치는 두 서버를 `ClientGroup` 으로 묶습니다(먼저 엽니다) |
| 함께 따라 하기 실습 | `day12_02_tool_policy.ipynb` | 조회 도구와 쓰기 도구를 나누고, 쓰기 전에 멈추는 지원 현황 에이전트의 쓰기 요청을 `Command` 로 거절하고 승인합니다. 커리어 메이트에 지원 현황 노드를 더하고, 권한 정책표를 금지, 승인, 조건 세 방법으로 지킵니다 |
| 함께 따라 하기 실습(스크립트) | `day12_03_fastmcp_server/` | FastMCP 로 도구 둘(자기소개서 글자 수 세기, 마감까지 남은 날)을 가진 MCP 서버를 만들고, 에이전트에 붙여 질문을 직접 입력하며 앞 대화에 이어 묻습니다. 안내는 폴더의 `README.md` |
| 함께 따라 하기 실습(스크립트) | `day12_04_sqlite_mcp/` | 폴더의 `mcp.json` 에 적은 공개 SQLite MCP 서버 mcp-sqlite 를 음반 가게 예시 DB(chinook)에 읽기 전용으로 연결하고, 직접 입력한 자연어 질문을 SQL 조회로 답하게 합니다. 안내는 폴더의 `README.md` |
| 함께 따라 하기 실습(스크립트) | `day12_05_code_mcp/` | 공개 코드 실행 MCP 서버 mcp-python-interpreter(내 컴퓨터에서 격리 없이 실행, 실행 전 승인)와 mcp-sqlite 를 `ClientGroup` 으로 묶어 한 에이전트에 붙이고, 질문에 적은 파일(chinook DB, H&M 거래 CSV 등)의 구조를 먼저 확인하고 SQL 조회, pandas 계산, matplotlib 차트로 분석해 보고서로 정리합니다. 안내는 폴더의 `README.md` |
| 함께 따라 하기 실습(Streamlit) | `day12_06_codex_image_mcp/` | FastMCP 서버가 Codex CLI(`codex exec`)를 불러 이미지를 만들고 `outputs/` 에 저장합니다. Streamlit 대화 화면에서 요청하면 에이전트가 그림 설명과 파일 이름을 보여 주고 승인을 받으며, 만든 이미지를 대화 안에 보입니다. 안내는 폴더의 `README.md` |
| 과제형 실습 | `day12_hw_01_discord_assistant/` | 과제 01 바이브코딩: 할 일과 공휴일 MCP 서버를 직접 만들고, 직접 찾아 고른 디스코드 MCP 서버와 `ClientGroup` 으로 묶어 할 일 관리, 오늘 할 일 추천과 알림, 채널 요약을 하는 디스코드 미니 비서입니다(심화: 영상 찾기, 이미지 만들기). 쓰기 도구는 권한 정책표대로 바로 실행하거나, 승인한 뒤 실행하거나, 막습니다. 안내는 폴더의 `README.md` |
| 과제형 실습 | `day12_hw_02_mcp_policy.ipynb` | 과제 02 코드 과제: 지원 현황 서버의 도구 목록과 권한 정책표, 쓰기 앞에서 멈추는 그래프와 승인, 거절을 단계마다 채우고 채점 셀로 확인합니다 |
| 노트북이 쓰는 도구 | `utils/` 폴더(제공 모듈, 고치지 않음): `application_graph.py`, `application_server.py`, `env_tools.py`, `router_graph.py`, `career_graph.py`, `question_router.py`, `career_data.py`, `career_tools.py`, `doc_search.py`, `rag_tools.py`, `db_tools.py`, `grounded_tools.py` | 지원 현황 서버 연결과 지원 현황 노드, 지원 현황 MCP 서버(`python utils/application_server.py <지원 현황 파일>` 로 띄움), 저장소 맨 위 `.env` 읽기, 11일차 커리어 메이트(Jev 분류 노드, 완성 그래프, 라우팅 함수), 공시 조회와 D-day 도구, 문서 검색 도구, DB 연결과 검색, 찾지 못함 안내 문장입니다 |
| 강사 시연 | `data/codex_applications.json` | 강사가 Codex 에 연결한 지원 현황 서버가 등록하는 파일입니다 |
| 읽기만 | `data/` 의 나머지 파일, `images/` | 공고, 공시, 지원 후보, 강사 예시 지원 현황, 노트북 그림입니다 |
| 노트북이 만드는 파일 | `checkpoint.db`, `mcp_server.log`(일차 폴더와 실습 폴더 넷), `data/class_applications.json`, `data/hw_applications.json`, `notes/` | 대화 기록과 멈춘 상태, MCP 서버가 남긴 기록, 노트북 02 의 수업용 지원 현황 사본, 과제 02 가 등록하는 지원 현황, 노트북 01 함께 따라 하기의 메모 폴더입니다 |

## 제출할 내용

과제를 마치면 아래를 채웁니다. 마감은 12-21(월) 18:00이고, 못 끝내면 12-22(화) 09:00 전까지 올립니다.

### 과제 01 바이브코딩 과제

- 폴더 `day12_hw_01_discord_assistant` 에서 마친 단계와 심화:
- 최종 선택한 그래프 구조와 고른 까닭:
- 고른 디스코드 MCP 서버와 까닭:
- 권한 정책표에서 "승인 후 실행", "금지"로 정한 도구와 조건을 단 도구:
- 할 일 추가를 승인했을 때와 다른 채널로 보내기를 거절했을 때의 결과:

### 과제 02 코드 과제

- 기초 3 권한 정책표에서 "승인 후 실행"으로 정한 도구:
- 응용 1 거절했을 때와 승인했을 때 지원 현황 파일의 전후 비교 결과:
- 응용 2 승인해 등록한 공고(공고 번호, 기업, 직무):

### 핵심 개념

노트북 01 기초 2, 노트북 02 응용 1~2 를 보고 내 말로 답합니다.

1. 노트북에서 지원 현황 MCP 서버에 연결할 때 호스트, MCP 클라이언트, MCP 서버는 각각 무엇이고, stdio 로 무엇을 주고받습니까?
   - 답:
2. 도구에 읽기 전용 표시가 있더라도 쓰기 도구는 내 코드의 `HumanInTheLoopMiddleware` 로 실행 앞에서 멈춰야 하는 까닭은 무엇이고, 멈춘 뒤 `Command` 로 승인할 때와 거절할 때 무엇이 달라집니까?
   - 답:

## 제출 전 확인

마친 항목은 `[ ]` 안에 알파벳 `v`를 적어 `[v]`로 바꿉니다.

- [ ] 과제 01 바이브코딩 과제의 README 에 단계마다 기술적 의사결정, 디스코드 서버 비교표, 권한 정책표를 적고, 그래프 구조 그림과 승인 화면 캡처를 `outputs/` 에 저장했습니다
- [ ] 과제 02 코드 과제를 끝까지 실행했고 채점 셀이 모두 "통과!"를 출력합니다
- [ ] 제출할 내용과 핵심 개념의 답을 적었습니다
- [ ] API 키, 디스코드 봇 토큰, DB 접속 주소를 노트북, README, `mcp.json` 에 적지 않았습니다
- [ ] commit 하고 push 했습니다

## 데이터 출처

- `data/my_disclosures.json`: 카카오가 제출한 공시의 제목과 날짜 6건입니다. 출처: 금융감독원 전자공시시스템(DART), 수집일 2026-12-03
- `data/my_postings.json`: 수업용 가상 공고 3건입니다. 실제 공고가 아닙니다.
- `data/candidates.json`: 6일차 선별기가 고른 지원 후보와 같은 형식의 수업용 예시 1건입니다.
- `data/sample_applications.json`: 수업용 가상 지원 현황입니다.
- 노트북 01 함께 따라 하기의 메모는 수업용으로 만든 가상의 글입니다.
- `day12_04_sqlite_mcp/data/chinook.db`, `day12_05_code_mcp/data/chinook.db`: 음반 가게 예시 DB Chinook 입니다. 원본은 lerocha/chinook-database(MIT 라이선스)이고, 파일은 sqlitetutorial.net 이 배포하는 `chinook.db` 와 같습니다.
- `day12_05_code_mcp/data/hm/`: Kaggle 대회 H&M Personalized Fashion Recommendations(H&M Group)의 데이터 일부로, 2019년 거래 10,000건과 그 상품, 고객 정보입니다. 대회 규칙에 따라 비상업적 교육 목적으로만 씁니다.
