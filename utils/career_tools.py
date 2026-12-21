"""10일차 도구를 11일차에 맞춘 완성본입니다. get_dday 는 마감일 대신 공고 번호를 받습니다."""

from langchain_core.tools import tool
from utils.career_data import dday_text, find_posting, list_disclosures


@tool
def find_disclosures(company: str) -> str:
    """기업 이름으로 그 기업의 최근 공시 3건을 찾습니다. 공시나 공시 목록을 물을 때 씁니다."""
    return list_disclosures(company)


@tool
def get_dday(posting_number: int) -> str:
    """공고 번호로 지원 마감일까지 남은 날을 알려 줍니다. 공고의 마감일이나 D-day 를 물을 때 씁니다."""
    posting = find_posting(posting_number)  # 번호로 공고를 찾습니다
    if posting is None:
        return f"공고 {posting_number}번을 찾을 수 없습니다. 공고 번호 확인이 필요합니다."
    if posting["deadline"] is None:
        return f"공고 {posting_number}번은 마감일이 정해지지 않았습니다. 공고 원문에서 지원 기간 확인이 필요합니다."
    return dday_text(posting["deadline"])
