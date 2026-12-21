"""9일차 제공 도구: 근거 판정(Groundedness 검증)과 찾지 못함 안내 문장.

노트북 03 의 기초 1 과 응용 1 에서 본문을 보여 줍니다. 이 파일은 고치지 않습니다.

- UNKNOWN: 문서와 도구 결과에서 근거를 찾지 못했을 때 사람에게 돌려주는 안내 문장입니다. 원문에서 직접 확인하도록 안내합니다.
- DEFAULT_THRESHOLD: 의미 검색 1위 유사도의 기준 기본값입니다. 노트북에서는 THRESHOLD 변수로 바꿔 봅니다.
- llm: 처음 쓸 때 만들어지는 모델입니다(가져오기만 할 때는 UPSTAGE_API_KEY 가 필요 없습니다).
- judge_grounded: 답의 내용이 검색된 문서에 있는지 판정해 Verdict 로 돌려줍니다.
"""

from typing import Literal

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_upstage import ChatUpstage
from pydantic import BaseModel, Field

UNKNOWN = "문서와 도구 결과에서 근거를 찾지 못했습니다. 원문에서 직접 확인해 주세요."
DEFAULT_THRESHOLD = 0.59


class LazyChat:
    """처음 쓸 때 ChatUpstage 를 만드는 자리입니다. 이 파일을 가져오기만 할 때는 키가 없어도 됩니다."""

    model = None

    def __getattr__(self, name):
        """처음 호출할 때 .env 를 읽고 모델을 만든 뒤 그 모델의 기능을 돌려줍니다."""
        if LazyChat.model is None:
            load_dotenv(".env", override=True)
            LazyChat.model = ChatUpstage(model="solar-mini-4-5", base_url="https://api.upstage.ai/v1", temperature=0)
        return getattr(LazyChat.model, name)


llm = LazyChat()
JUDGE_RULE = "질문과 답, 검색된 문서를 보고 답의 내용이 검색된 문서에 적혀 있는지 판정한다. 적혀 있으면 근거 있음, 없거나 다르면 근거 없음이다. 근거 있음이면 근거 문장을 검색된 문서에서 그대로 옮겨 적는다."


class Verdict(BaseModel):
    """답이 검색된 문서에 있는지에 대한 판정입니다."""

    verdict: Literal["근거 있음", "근거 없음"] = Field(description="답의 내용이 검색된 문서에 있으면 근거 있음, 없으면 근거 없음")
    evidence_sentence: str | None = Field(default=None, description="답을 뒷받침하는 근거 문장을 검색된 문서에서 그대로 옮긴 글, 없으면 비움")
    reason: str = Field(description="판정한 까닭 한 문장")


def judge_grounded(question, answer, docs):
    """답의 내용이 검색된 문서에 있는지 판정합니다. 판정을 읽지 못하면 None 을 돌려줍니다."""
    parts = [f"[근거 {n}, 쪽 {doc.metadata['page']}]\n{doc.page_content}" for n, doc in enumerate(docs, start=1)]  # 청크마다 번호와 쪽을 붙입니다
    messages = [SystemMessage(JUDGE_RULE), HumanMessage("[근거]\n" + "\n\n".join(parts) + f"\n\n질문: {question}\n답: {answer}")]
    result = llm.with_structured_output(Verdict, include_raw=True).invoke(messages)  # 판정을 Verdict 로 받습니다
    return result["parsed"]  # 읽지 못하면 None 입니다