"""노트북과 모듈이 가져와 씁니다. 이 파일은 고치지 않습니다.

저장소 맨 위 .env 의 키를 읽는 함수입니다. 업데이트.py 는 .env 를 다른 폴더로 복사하지 않으므로,
어느 폴더(일차 폴더, 내작업 안의 일차 폴더, 과제 폴더)에서 실행해도 위로 올라가 저장소 맨 위 .env 를 찾아 읽습니다.
저장소 맨 위는 업데이트.py 가 있는 폴더입니다(못 찾으면 .env 와 pyproject.toml 이 함께 있는 폴더). 일차 폴더나 내작업에 남은 옛 .env 사본은 읽지 않습니다.
"""

import os
import unicodedata
from pathlib import Path

from dotenv import dotenv_values


def _has_update_script(folder):
    """폴더에 업데이트.py 가 있는지 봅니다(맥과 윈도우의 한글 파일 이름 꼴 차이를 맞춰 비교)."""
    try:
        return any(unicodedata.normalize("NFC", name) == "업데이트.py" for name in os.listdir(folder))
    except OSError:
        return False


def find_env(start=None):
    """start 폴더(없으면 지금 폴더)에서 위로 올라가며 저장소 맨 위의 .env 경로를 찾습니다. 못 찾으면 가장 가까운 위쪽 .env 를, 그것도 없으면 None 을 돌려줍니다."""
    here = Path(start or Path.cwd()).resolve()
    folders = [here, *here.parents]  # 지금 폴더부터 맨 위 폴더까지
    for folder in folders:
        if (folder / ".env").is_file() and _has_update_script(folder):  # 학생 저장소 맨 위
            return folder / ".env"
    for folder in folders:
        if (folder / ".env").is_file() and (folder / "pyproject.toml").is_file():  # 업데이트.py 가 없는 곳(강사 PC 등)의 저장소 맨 위
            return folder / ".env"
    for folder in folders:
        if (folder / ".env").is_file():
            return folder / ".env"
    return None


def load_env(start=None):
    """저장소 맨 위 .env 의 키를 환경 변수로 둡니다. 빈 값은 쓰지 않습니다. 읽은 .env 경로를 돌려줍니다."""
    env = find_env(start)
    if env is None:
        raise FileNotFoundError("저장소 맨 위 .env 를 찾지 못했습니다. sesac-step2-practice 폴더 맨 위의 .env 에 키를 적고 저장합니다.")
    for key, value in dotenv_values(env).items():
        if value:  # 빈 값은 쓰지 않습니다
            os.environ[key] = value
    return env
