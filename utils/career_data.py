"""노트북이 가져와 씁니다. 이 파일은 고치지 않습니다.

10일차 제공 도구 함수: 기업 공시 읽기, 마감일까지 남은 날 계산, 공고 번호로 공고 찾기입니다.

- 이 함수들에서 생기는 실패(없는 기업, 틀린 마감일)는 예외를 던지지 않고 안내 문장으로 돌려줍니다.
- DISCLOSURES_PATH 는 읽을 공시 파일, TODAY 는 기준 날짜(None 이면 오늘), POSTINGS 는 번호를 붙인 공고 목록입니다.
"""

import calendar
import json
import re
from datetime import date
from pathlib import Path

DISCLOSURES_PATH = "data/my_disclosures.json"  # 공시 도구가 읽는 파일입니다
TODAY = None  # None 이면 실행한 날의 날짜를 씁니다
POSTINGS = []  # 노트북이 번호를 붙인 공고 목록을 넣습니다


def list_disclosures(company):
    """기업의 최근 공시 3건을 날짜와 제목 줄로 돌려줍니다."""
    items = json.loads(Path(DISCLOSURES_PATH).read_text(encoding="utf-8"))
    mine = [item for item in items if item["company"] == str(company).strip()]
    if not mine:
        return "기업을 찾을 수 없습니다. 기업 이름 확인이 필요합니다."
    mine.sort(key=lambda item: item["date"], reverse=True)  # 최근 날짜가 위로 옵니다
    return "\n".join(f"{item['date']} {item['title']}" for item in mine[:3])


def dday_text(deadline):
    """마감일까지 남은 날을 글로 돌려줍니다."""
    if not isinstance(deadline, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline.strip()):
        return "마감일 형식이 올바르지 않습니다. YYYY-MM-DD 형식이 필요합니다."
    year, month, day = (int(part) for part in deadline.strip().split("-"))
    if year < 1 or not 1 <= month <= 12 or not 1 <= day <= calendar.monthrange(year, month)[1]:
        return "존재하지 않는 날짜입니다. 마감일 확인이 필요합니다."
    due = date(year, month, day)
    left = (due - (TODAY or date.today())).days  # 마감일에서 기준 날짜를 뺀 날수입니다
    if left == 0:
        return f"D-DAY (마감일 {due.isoformat()})"
    if left > 0:
        return f"D-{left} (마감일 {due.isoformat()})"
    return f"마감일이 지났습니다(마감일 {due.isoformat()})"


def find_posting(posting_number):
    """공고 번호로 공고를 찾습니다."""
    for posting in POSTINGS:
        if posting.get("posting_number") == posting_number:
            return posting
    return None
