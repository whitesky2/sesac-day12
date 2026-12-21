# 12일차 실습 06 Codex 이미지 생성 MCP

FastMCP 로 만든 MCP 서버가 Codex CLI 를 하위 프로그램으로 불러 이미지를 만들고, 만든 이미지를 `outputs/` 에 파일로 저장합니다. 내 파이썬 함수뿐 아니라 이미 쓰고 있는 프로그램(Codex)도 MCP 도구로 감싸 에이전트에 붙일 수 있습니다. 이미지 한 장에 30초에서 몇 분이 걸리고 내 ChatGPT 계정의 Codex 사용량을 쓰므로, 에이전트는 이미지를 만들기 전에 그림 설명과 파일 이름을 보여 주고 내 승인을 받습니다. 노트북 대신 Streamlit 대화 화면으로 실행합니다.

## 파일

| 파일 또는 폴더 | 하는 일 |
|---|---|
| `image_server.py` | MCP 서버입니다. 도구 `generate_image` 가 `codex exec` 를 실행해 이미지를 만들고 `outputs/` 에 PNG 로 저장합니다. 한 번에 180초까지만 기다립니다 |
| `mcp.json` | 서버 이름과 서버를 띄우는 명령을 적은 설정 파일입니다. `streamlit_app.py` 가 읽습니다 |
| `streamlit_app.py` | Streamlit 대화 화면입니다. 서버의 도구를 에이전트에 붙여 이미지 요청에 답하게 하고, `generate_image` 앞에서 멈춰 승인, 거절 버튼을 보입니다. 만든 이미지를 대화 안에 보입니다 |
| `tests/test_image_server.py` | 테스트 파일입니다. 모델 없이 서버를 띄워 도구 표시를 보고, 쓸 수 없는 파일 이름으로 도구를 불러 거절되는지 확인합니다. `uv run python tests/test_image_server.py` 로 실행하고, `--generate` 를 붙이면 Codex 사용량을 써서 이미지를 한 장 실제로 만듭니다 |
| `outputs/` | 만든 이미지가 저장되는 폴더입니다. 이미지는 GitHub 에 올리지 않습니다(`.gitignore`) |
| `checkpoint.db`, `mcp_server.log` | 앱에서 요청하면 생깁니다. 대화와 멈춘 상태를 저장하는 파일과 서버 기록입니다 |

## 실행 순서

```bash
cd 내작업/day12_MCP_도구권한/day12_06_codex_image_mcp
```

### 준비 Codex CLI 확인

서버는 터미널 명령 `codex` 를 부릅니다. VS Code 의 Codex 확장과 별도로 Codex CLI 가 설치되어 있어야 합니다. 터미널에서 아래 명령을 실행합니다.

```bash
codex --version
codex login status
```

- `codex-cli` 와 버전 번호가 나오면 설치되어 있습니다. 명령을 찾을 수 없다고 나오면 `npm install -g @openai/codex` 로 설치하고 터미널을 닫았다가 새로 엽니다
- Windows PowerShell 에서 스크립트를 실행할 수 없다는 오류가 나면 `codex.cmd --version` 처럼 `codex.cmd` 로 실행합니다. 서버는 `codex.cmd` 를 찾아 실행합니다
- `Logged in using ChatGPT` 가 나오면 로그인되어 있습니다. 아니면 `codex login` 을 실행해 브라우저에서 ChatGPT 계정으로 로그인합니다

### 1단계 서버 코드 읽기

`image_server.py` 를 엽니다. 아래 네 곳을 찾습니다.

- `command` 리스트: `codex exec` 를 대화 없이 한 번 실행하는 옵션입니다. `-s read-only` 로 Codex 가 파일을 쓰지 못하게 하고, `--json` 으로 진행 이벤트를 JSON 줄로 받고, 마지막 `-` 로 요청을 표준 입력으로 보냅니다
- 저장 위치: Codex 는 만든 이미지를 `~/.codex/generated_images/<스레드 ID>/` 에 저장합니다(Windows 는 `%USERPROFILE%\.codex\generated_images`). 서버는 `--json` 의 첫 이벤트에서 스레드 ID 를 읽고, 그 폴더의 이미지를 `outputs/` 로 복사합니다
- `save_path`: 파일 이름을 영문, 숫자, `-`, `_` 로만 받습니다. `../` 처럼 `outputs/` 밖을 가리키는 이름은 Codex 를 부르기 전에 거절하고, 같은 이름의 파일이 있으면 덮어쓰지 않고 `-2` 를 붙입니다
- 도구 표시: `readOnlyHint` 는 False(파일을 씀), `destructiveHint` 는 False(덮어쓰지 않음), `openWorldHint` 는 True(바깥 서비스 Codex 를 씀)입니다

`CODEX_TIMEOUT` 은 180초입니다. 에이전트가 MCP 도구 결과를 기다리는 기본 시간(300초)보다 짧게 두어, 시간이 넘으면 서버의 안내 문장이 먼저 돌아오게 했습니다.

### 2단계 대화 화면에서 요청하고 승인하기

```bash
uv run python -m streamlit run streamlit_app.py
```

`streamlit_app.py` 는 요청을 받을 때마다 `mcp.json` 의 `image` 서버를 이 폴더에서 `uv run python image_server.py` 로 띄웁니다. 이 폴더에서 실행하므로 `uv` 가 저장소 맨 위의 `pyproject.toml` 을 찾아 저장소의 `.venv` 로 서버를 실행합니다. 터미널에 `langchain.mcp` 가 베타라는 경고가 나올 수 있습니다.

브라우저에 대화 화면이 열리면 아래 차례로 해 봅니다.

1. 아래 입력 칸에 요청을 적습니다. 예: "포트폴리오 첫 화면에 쓸 밝은 일러스트를 만들어 줘. 데이터 분석가가 노트북으로 차트를 보는 장면으로"
2. 모델이 `generate_image` 를 부르면 실행 앞에서 멈추고, 모델이 정한 그림 설명(`prompt`)과 파일 이름(`filename`)이 노란 상자에 나옵니다. 그림 설명을 읽고 **승인** 을 누르면 Codex 가 이미지를 만듭니다. 한 장에 30초 안팎(2026-12-20 실행에서 29초)이 걸립니다
3. 만든 이미지가 대화 안에 바로 보이고, 모델이 저장 경로를 알려 줍니다. 앞에서 만든 이미지도 대화 기록과 함께 계속 보입니다
4. 같은 대화에서 이어 요청합니다. 예: "방금 그림을 저녁 분위기로 바꿔 줘". 대화가 체크포인터(`checkpoint.db`)에 저장되어 있어 모델이 앞의 그림 설명을 알고 새 그림 설명을 정합니다
5. 한 번은 **거절** 을 눌러 봅니다. Codex 를 부르지 않고 그 요청을 끝냅니다

왼쪽 사이드바의 **새 대화** 를 누르면 새 thread_id 로 앞 대화 없이 시작합니다. 이미지 한 장마다 내 Codex 사용량을 쓰므로 승인은 확인에 필요한 만큼만 합니다.

### 3단계 이미지 저장 위치 확인

Codex 는 만든 이미지를 `~/.codex/generated_images/<스레드 ID>/` 에 저장합니다(Windows 는 `%USERPROFILE%\.codex\generated_images`). 서버의 `generate_image` 가 그 원본을 이 폴더의 `outputs/<filename>.png` 로 복사하고, 화면은 도구 결과의 저장 경로를 읽어 `outputs/` 의 파일을 보입니다. VS Code 에서 `outputs/` 를 열어 화면에서 본 이미지가 있는지 봅니다.

## 확인할 것

- [ ] `image_server.py` 에서 도구 표시 셋과, 쓸 수 없는 파일 이름을 Codex 를 부르기 전에 거절하는 곳을 찾았습니다
- [ ] 승인 대기에서 모델이 정한 그림 설명과 파일 이름을 읽고 승인해, 대화 안에 이미지가 보이는 것을 봤습니다
- [ ] "방금 그림을 저녁 분위기로 바꿔 줘" 처럼 이어 요청해, 모델이 앞 그림을 바탕으로 새 그림 설명을 정하는 것을 봤습니다
- [ ] 거절을 눌러 Codex 를 부르지 않고 요청이 끝나는 것을 봤습니다
- [ ] `outputs/` 에 저장된 이미지를 열어 봤습니다

## 주의할 것

- 사용량: 이미지 한 장마다 내 ChatGPT 계정의 Codex 사용량을 씁니다. 확인에 필요한 만큼만 만듭니다
- 시간: 한 장에 30초에서 몇 분이 걸립니다. 180초가 넘으면 서버가 Codex 를 멈추고 안내 문장을 돌려줍니다
- 저장 위치: `outputs/` 의 이미지는 복사본이고, 원본은 `~/.codex/generated_images/` 에 남습니다
