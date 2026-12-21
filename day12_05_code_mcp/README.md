# 12일차 실습 05 코드 실행 MCP 자동 분석

공개된 코드 실행 MCP 서버 mcp-python-interpreter 와 실습 04 의 mcp-sqlite 를 한 에이전트에 함께 붙입니다. 두 서버는 `mcp.json` 에 적고, fastmcp 의 `ClientGroup` 으로 묶어 연결합니다. 묶으면 도구 이름 앞에 서버 이름이 붙습니다. 질문에 데이터 파일 이름이나 경로(`data/chinook.db`, `data/hm/transactions.csv` 등)를 적으면, 에이전트가 표와 열 구조를 먼저 확인하고 SQL 이나 pandas 코드로 분석합니다. 차트도 matplotlib 코드로 그려 `outputs/` 에 저장합니다. 코드 실행 서버는 내 컴퓨터에서 격리 없이 코드를 실행하므로, 모델이 쓴 코드는 실행 전에 화면에 보이고 내가 승인해야 실행됩니다. 노트북 02 의 승인 미들웨어(`HumanInTheLoopMiddleware`)를 씁니다. 노트북 대신 스크립트 파일로 실행합니다.

격리 실행 서버로 쓰이던 mcp-run-python 은 2026-01 에 개발이 멈췄고, 만든 곳이 "pyodide 안에서 적당한 속도로 파이썬을 안전하게 실행할 방법이 없다"고 밝혔습니다(2026-12-18 확인). 이 실습에서 쓰는 mcp-python-interpreter 도 격리가 없습니다. 그래서 이 실습에서는 격리 대신, 사람이 코드를 읽고 승인한 뒤에만 실행합니다. 코드를 격리해 실행하는 방법(컨테이너)은 19일차에 다룹니다.

## 파일

| 파일 또는 폴더 | 하는 일 |
|---|---|
| `mcp.json` | 띄울 MCP 서버 둘(`db`, `python`)의 설정입니다. 서버 이름마다 명령(`command`), 인자(`args`), 환경 변수(`env`)를 적습니다 |
| `analyze_agent.py` | 묶은 도구 가운데 셋을 한 에이전트에 붙여 입력한 질문에 답하게 하고, `python_run_python_code` 앞에서 멈춰 승인을 받습니다 |
| `tests/test_servers.py` | 테스트 파일입니다. 모델 없이 두 서버를 `ClientGroup` 으로 묶어 바뀐 도구 이름을 보고, SQL 조회와 코드 실행을 직접 불러 봅니다. `uv run python tests/test_servers.py` 로 실행합니다 |
| `data/chinook.db`, `data/chinook.yml` | 실습 04 와 같은 음반 가게 예시 DB 와 표, 열 설명입니다 |
| `data/hm/` | H&M 거래 CSV 세 개입니다(아래 표) |
| `outputs/` | 에이전트가 그린 차트(png)와 보고서(`report.md`)가 저장되는 폴더입니다. 차트와 보고서는 GitHub 에 올리지 않습니다(`.gitignore`) |
| `checkpoint.db`, `mcp_server.log` | 스크립트를 실행하면 생깁니다. 대화와 멈춘 상태를 저장하는 체크포인터 파일과 두 서버의 기록입니다 |

`data/hm/` 의 CSV 는 다음과 같습니다.

| 파일 | 내용 |
|---|---|
| `transactions.csv` | 2019년 거래 10,000건. `t_dat` 거래 날짜, `customer_id` 고객 번호(C00000 꼴), `article_id` 상품 번호, `price` 가격, `sales_channel_id` 판매 채널 번호(1 또는 2) |
| `articles.csv` | 상품 7,048개. 상품 이름, 종류(`product_type_name`), 상품군(`product_group_name`), 색, 큰 분류(`index_group_name`) 등 |
| `customers.csv` | 고객 9,802명. 회원 상태(`club_member_status`), 소식 받는 빈도, 나이(`age`) |

`price` 는 실제 가격이 아니라 원본 대회 데이터에서부터 비율로 바꿔 둔 값입니다. 그래서 금액의 크기보다 달끼리, 채널끼리 견주는 데 씁니다. 판매 채널 번호 1, 2 의 뜻은 원본 데이터에 적혀 있지 않습니다.

## 준비

두 서버는 uv 에 들어 있는 `uvx` 로 띄웁니다. 처음 실행할 때 서버를 내려받느라 시간이 걸리므로(코드 실행 서버는 패키지 70여 개), 수업 전에 한 번 받아 둡니다.

```bash
uvx --with mcp==1.30.0 mcp-sqlite==0.3.2 --help
uvx --python 3.12 --from mcp-python-interpreter==1.2.3 --with mcp==1.30.0 --with fastmcp==3.4.16 --with pandas==3.1.2 --with matplotlib==3.11.2 mcp-python-interpreter --help
```

## 실행 순서

```bash
cd 내작업/day12_MCP_도구권한/day12_05_code_mcp
```

### 1단계 서버 설정 읽기

`mcp.json` 을 엽니다. 실습 04 와 같은 형식이고, 서버가 둘입니다.

- `db`: 실습 04 의 mcp-sqlite 를 `data/chinook.db` 에 연결합니다.
- `python`: mcp-python-interpreter 1.2.3 입니다. `--with` 로 이 서버가 맞춰 만들어진 MCP 파이썬 SDK 1 버전(`mcp==1.30.0`)과 pandas, 차트를 그리는 matplotlib 를 함께 받습니다. 서버가 버전을 정하지 않고 받는 fastmcp 도 3.4.16 으로 고정합니다. 정하지 않으면 내려받을 때마다 다른 버전이 와서 `mcp==1.30.0` 과 맞지 않을 수 있습니다. `--python 3.12` 는 내 `.venv` 와 같은 파이썬 3.12 로 서버를 띄웁니다. `--dir .` 은 코드를 실행할 폴더이고, 스크립트가 서버의 작업 폴더(`cwd`)를 이 실습 폴더로 주므로 `.` 은 이 폴더입니다. `--dir` 은 실행할 폴더를 정할 뿐 막는 장치가 아닙니다. 이 서버에는 격리가 없어서, 실행한 코드는 실습 폴더 밖 파일과 키가 적힌 저장소 맨 위 `.env` 도 읽을 수 있습니다. 그래서 모델이 쓴 코드는 실행 전에 사람이 읽고 승인해야 합니다. `env` 의 `PYTHONUTF8` 은 Windows 에서도 실행한 코드의 한글 출력이 깨지지 않게 하고, `MPLBACKEND` 의 `Agg` 는 차트를 창으로 띄우지 않고 파일로만 저장하게 합니다.

`analyze_agent.py` 에서 두 서버를 묶는 줄을 찾습니다.

```python
group = ClientGroup({"db": Client(server_transport("db"), timeout=300),
                     "python": Client(server_transport("python"), timeout=300)})
```

`ClientGroup` 에 넘긴 딕셔너리의 키(`db`, `python`)가 도구 이름 앞에 붙는 서버 이름입니다. 이렇게 서버 이름을 도구 이름 앞에 붙여 서버별로 이름을 나누는 것을 네임스페이스라고 합니다. 여러 서버가 같은 이름의 도구를 내놓아도 묶은 뒤에는 이름이 겹치지 않습니다. 바뀐 이름의 도구를 부르면 `ClientGroup` 이 원래 서버에 원래 도구 이름으로 보냅니다. `timeout=300` 은 요청 하나를 기다리는 최대 시간(초)입니다. 서버 연결만 넘기면 `MCPAdapter` 가 이 값을 붙여 주지만, `Client` 를 직접 만들 때는 직접 줍니다.

그 아래 `USE_TOOLS` 와 `APPROVAL_TOOL` 에는 바뀐 이름(`db_sqlite_execute`, `python_run_python_code`)을 적습니다. 옛 이름 `run_python_code` 를 `interrupt_on` 에 적으면 오류 없이 지나가고, 코드는 승인 없이 바로 실행됩니다. 두 서버 모두 도구에 읽기 전용 표시(`readOnlyHint`)를 달지 않아 노트북 02 처럼 표시로 승인 대상을 고를 수 없으므로, 이렇게 도구 이름으로 고릅니다.

`SYSTEM_PROMPT` 에는 표 이름, 열 이름, 파일 경로를 적지 않습니다. 사용자가 질문에 적은 파일을 에이전트가 직접 열어 구조부터 확인하기 때문입니다. 차트 줄에는 한글이 깨지지 않게 글꼴을 지정하라는 지침(Windows 는 Malgun Gothic, Mac 은 AppleGothic)이 있습니다.

### 2단계 분석 질문과 승인

```bash
uv run python analyze_agent.py
```

처음에 서버가 내놓은 도구 12개 가운데 붙인 도구 셋(`db_sqlite_get_catalog`, `db_sqlite_execute`, `python_run_python_code`)이 나옵니다. 도구 이름 앞에 서버 이름(`db_`, `python_`)이 붙어 있습니다. 나머지(`python_install_package`, `python_write_file` 등)는 붙이지 않습니다. 붙였다면 승인 없이 패키지를 설치하거나 파일을 쓸 수 있습니다. 처음에 `langchain.mcp` 가 베타라는 경고가 한 번 나옵니다.

`질문(끝내려면 빈 줄):` 이 나오면 파일 경로를 적은 질문을 직접 입력합니다. 예시 질문은 `analyze_agent.py` 위쪽 주석에 있습니다. 에이전트는 먼저 그 파일의 표와 열(CSV 는 열 이름과 앞 몇 줄)을 확인하고 분석합니다.

모델이 `python_run_python_code` 를 부르면 `[승인 대기]` 아래에 안내 문장, 인자, 실행할 코드가 나오고 "이 코드를 실행할까요? (y/n)" 를 묻습니다. `code` 만이 아니라 다른 인자도 봅니다. `execution_mode` 가 `subprocess` 이면 코드를 새 파이썬 프로세스에서 실행하고, 없으면 서버 프로세스 안에서 실행합니다. `save_as` 가 있으면 코드를 그 이름의 파일로 저장합니다(1.2.3 에서는 이 폴더 밖 경로에도 저장됩니다). 코드가 무엇을 읽고 무엇을 출력하는지 읽은 뒤 `y` 를 입력합니다. 승인하면 코드가 실행되고, 모델이 출력의 숫자로 답합니다.

| 예시 질문 | 맞는 답 |
|---|---|
| data/chinook.db 에서 고객이 3명 이상인 나라마다 고객 1인당 총 구매액의 중앙값과 표준편차를 구하고, 표준편차가 가장 큰 나라를 알려 줘. | 표준편차가 가장 큰 나라는 USA(고객 13명, 중앙값 39.62, 표준편차 3.18)입니다. 나머지는 Germany(4명, 37.62, 3.00), France(5명, 38.62, 1.14), Brazil(5명, 37.62, 0.89), Canada(8명, 37.62, 0.74), United Kingdom(3명, 37.62, 0.00)입니다(달러, pandas `std()` 의 표본 표준편차) |
| data/hm/transactions.csv 로 월별 매출(price 합계) 추이를 구해 매출이 가장 큰 달을 알려 주고, 판매 채널별 평균 가격도 비교해 줘. | 매출이 가장 큰 달은 2019-06(28.4456, 1,134건), 가장 작은 달은 2019-02(18.0466). 채널 1 평균 0.0221, 채널 2 평균 0.0303 |

### 3단계 이어 묻기와 차트

같은 실행에서 둘째 질문에 이어 "방금 구한 월별 매출 추이를 선 차트로 그려 outputs/ 에 저장해 줘"라고 묻습니다. 파일 경로를 다시 적지 않아도 모델이 앞 대화의 `data/hm/transactions.csv` 로 차트 코드를 쓰면 앞 대화를 기억한 것입니다. 실행할 때 나온 `thread_id(대화 id)` 로 대화가 `checkpoint.db` 에 저장되고, 같은 실행 안의 질문은 이 대화로 이어집니다.

승인 대기에 나온 코드에서 글꼴을 지정하는 줄(`Malgun Gothic` 이나 `AppleGothic`)과 `outputs/` 에 png 로 저장하는 줄을 찾습니다. 파일을 쓰는 코드이므로 저장 위치를 읽고 승인합니다. `[답]` 에 나온 경로의 차트를 VS Code 로 열어 제목과 축의 한글이 보이는지 봅니다.

이어서 "지금까지의 분석 결과를 차트와 함께 보고서로 정리해 줘" 라고 묻습니다. 승인한 코드가 `outputs/report.md` 를 쓰면, VS Code 에서 그 파일을 열고 미리보기(**Markdown: Open Preview**)로 요약, 표, 차트가 함께 보이는지 봅니다.

### 4단계 거절해 보기

```text
data/hm/ 의 CSV 로 고객을 연령대로 나눠, 연령대별 상품 큰 분류(index_group_name) 비중을 구해 줘
```

이번에는 `n` 을 입력합니다. 코드는 실행되지 않고 "코드 실행을 거절해 이 질문을 끝냈습니다." 가 나온 뒤 다음 질문을 받습니다. 거절한 뒤에도 모델에게 이어 가게 두면, 모델이 다른 도구로 어림 계산을 하다 틀린 답을 낼 수 있습니다. 그래서 거절하면 모델을 다시 부르지 않고 그 질문을 끝냅니다. 대화는 이어지므로 같은 질문을 다시 보내 이번에는 승인해 봐도 됩니다. 빈 줄을 입력하면 끝납니다.

### 5단계 내 분석 질문

내 질문을 입력합니다. 내 CSV 파일을 이 폴더에 넣고 그 경로를 적어 물어도 됩니다. 코드의 출력은 모델에 전달되므로 개인 정보가 든 파일은 쓰지 않습니다.

- data/chinook.db 에서 장르별 곡 길이의 중앙값을 분 단위로 구해 가장 긴 장르 세 개를 알려 줘

## 확인할 것

- [ ] `붙인 도구:` 줄에서 도구 이름 앞에 서버 이름(`db_`, `python_`)이 붙은 것을 봤습니다
- [ ] 승인 대기에서 코드와 인자를 읽고 승인해, 모델이 출력의 숫자로 답하는 것을 봤습니다
- [ ] 이어 묻는 질문으로 차트를 그려 `outputs/` 에 저장된 차트를 열어 봤습니다
- [ ] 보고서를 요청해 `outputs/report.md` 를 미리보기로 열어 봤습니다
- [ ] 거절하면 코드가 실행되지 않고 요청이 끝나는 것을 봤습니다

## 데이터 출처

- `data/chinook.db`, `data/chinook.yml`: 실습 04 와 같습니다. 원본은 [lerocha/chinook-database](https://github.com/lerocha/chinook-database)(MIT 라이선스, Copyright (c) 2008-2024 Luis Rocha)이고, 파일은 [sqlitetutorial.net](https://www.sqlitetutorial.net/sqlite-sample-database/) 이 배포하는 `chinook.db` 와 같습니다. 고객과 직원은 지어낸 이름이고 주문은 무작위로 만든 데이터입니다.
- `data/hm/`: Kaggle 대회 [H&M Personalized Fashion Recommendations](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations)(H&M Group, 2022)의 데이터 일부를 수업용으로 줄인 것입니다. 2019년 거래 가운데 고객 정보가 있는 거래 10,000건을 무작위로 뽑고, 그 거래에 나온 상품과 고객만 남겼습니다. 고객 번호는 C00000 꼴로 바꿨습니다. 대회 규칙에 따라 비상업적 교육 목적으로만 씁니다.
