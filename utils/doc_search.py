"""노트북이 가져와 씁니다. 이 파일은 고치지 않습니다.

10일차 제공 도구: 사업보고서와 공고에서 질문과 가까운 내용을 찾는 도구 search_documents 입니다.

- 검색은 8일차 rag_tools.py 의 search_chunks 가 맡고, 이 파일은 그 결과를 모델이 읽을 글로 바꿉니다.
- 청크 글에 붙은 HTML 태그를 없애고, 그림은 설명 글로 바꾸어 모델에 보냅니다.
- 조회 개수(count)는 1 이상 3 이하 정수입니다. 범위 밖의 값은 오류 대신 안내 문장으로 돌아옵니다.
"""

import re

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from utils.rag_tools import search_chunks


class SearchInput(BaseModel):
    """문서 검색 도구가 받는 인자입니다."""

    query: str = Field(description="찾을 내용을 담은 검색 문장")
    count: int = Field(default=3, ge=1, le=3, description="가져올 근거 개수(1 이상 3 이하)")


@tool(args_schema=SearchInput)
def search_documents(query: str, count: int = 3) -> str:
    """사업보고서와 공고에서 질문과 가까운 내용을 찾아 쪽 번호와 함께 돌려줍니다. 문서 속 내용을 물을 때 씁니다."""
    results = search_chunks(query, k=count)  # 8일차 검색 함수를 그대로 부릅니다
    if not results:
        return "검색 결과가 없습니다. 질문을 바꿔 다시 검색해야 합니다."
    lines = []
    for doc, score in results:
        html = re.sub(r"<img[^>]*alt=\"([^\"]*)\"[^>]*>", r" \1 ", doc.page_content)  # 그림은 설명 글(alt)만 남깁니다
        text = " ".join(re.sub(r"<[^>]+>", " ", html).split())[:300]  # HTML 태그를 벗기고 줄바꿈을 공백으로 바꾼 뒤 앞 300자만 씁니다
        if doc.metadata.get("doc_type") == "공고":
            lines.append(f"[공고] {text} (유사도 {score:.2f})")
        else:
            lines.append(f"[쪽 {doc.metadata.get('page')}] {text} (유사도 {score:.2f})")
    return "\n".join(lines)


search_documents.handle_validation_error = "조회 개수는 1 이상 3 이하 정수입니다."  # 범위 밖 값이면 예외 대신 이 문장이 관찰로 돌아갑니다
