"""8일차 제공 도구: 데이터베이스 연결, 청크 적재, 공고 한 건을 청크로 바꾸기.

노트북에서 가져와 사용합니다. 이 파일은 고치지 않습니다.

- DB 접속 주소는 .env의 SUPABASE_DB_URL에서 읽습니다. DB 접속 주소에는 비밀번호가 들어 있어 노트북과 README에 적지 않습니다.
- 청크 테이블 이름은 chunks이고, 테이블의 열로 쓰는 메타데이터는 company, doc_type, page 입니다.
- 응용에서 쓰는 doc_type 값은 "사업보고서"와 "공고"이고, 공고 청크의 page는 0입니다. 기초와 함께 따라 하기의 예시 청크는 "FAQ", "위키백과" 같은 다른 값을 씁니다.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import asyncpg
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_postgres import PGEngine

TABLE = "chunks"


def _plain_url():
    """.env 에서 SUPABASE_DB_URL 을 읽어 postgresql:// 로 시작하는 DB 접속 주소로 돌려줍니다. 끝에 붙은 ?sslmode=require 같은 옵션은 잘라 냅니다."""
    load_dotenv(".env", override=True)
    url = os.getenv("SUPABASE_DB_URL")
    if not url:
        raise ValueError(".env 파일에 SUPABASE_DB_URL=DB 접속 주소 한 줄을 적고 저장한 뒤 다시 실행합니다.")
    url = url.split("?")[0]  # DB 접속 주소 끝의 ? 뒤 옵션은 LangChain 접속 방식에 맞지 않아 잘라 냅니다
    for prefix in ("postgresql+asyncpg://", "postgres://"):
        if url.startswith(prefix):
            url = "postgresql://" + url[len(prefix):]
    return url


def connect_db():
    """SUPABASE_DB_URL로 Supabase에 연결하는 엔진을 만듭니다."""
    url = _plain_url()
    return PGEngine.from_connection_string("postgresql+asyncpg://" + url[len("postgresql://"):])  # LangChain은 asyncpg로 접속하는 주소 형식을 사용합니다


def _ask_database(sql, *values):
    """SQL 한 줄을 데이터베이스에 보내 결과 첫 행의 첫 열 값을 돌려줍니다."""
    url = _plain_url()

    async def ask():
        """asyncpg 로 연결해 값을 하나 읽고 연결을 닫습니다."""
        connection = await asyncpg.connect(url)
        found = await connection.fetchval(sql, *values)
        await connection.close()
        return found

    with ThreadPoolExecutor(max_workers=1) as pool:  # 노트북에서는 이미 이벤트 루프가 실행 중이므로 따로 만든 스레드에서 조회합니다
        return pool.submit(asyncio.run, ask()).result()


def table_exists():
    """chunks 테이블이 데이터베이스에 있으면 True 입니다."""
    return _ask_database("SELECT to_regclass($1)", "public." + TABLE) is not None


def chunk_ids(chunks):
    """청크마다 내용에서 정한 id를 만듭니다. 같은 청크는 늘 같은 id입니다."""
    ids = []
    for chunk in chunks:
        meta = chunk.metadata
        key = "|".join([str(meta.get("company")), str(meta.get("doc_type")), str(meta.get("page")), str(meta.get("id")), chunk.page_content])
        ids.append(str(uuid.uuid5(uuid.NAMESPACE_URL, key)))  # 글과 메타데이터가 같으면 항상 같은 uuid5가 나옵니다
    return ids


def load_chunks(store, chunks):
    """같은 기업과 문서 종류의 행을 지우고 청크를 적재합니다. 다시 실행해도 행이 겹치지 않습니다."""
    groups = []
    for chunk in chunks:
        group = (chunk.metadata["company"], chunk.metadata["doc_type"])
        if group not in groups:
            groups.append(group)
    for company, doc_type in groups:
        store.delete(filter={"company": company, "doc_type": doc_type})  # company 와 doc_type 두 열의 값이 모두 같은 행만 지웁니다
    store.add_documents(chunks, ids=chunk_ids(chunks))
    return len(chunks)


def count_chunks(store, company, doc_type):
    """기업과 문서 종류가 같은 행이 몇 개인지 셉니다."""
    sql = f"SELECT count(*) FROM {TABLE} WHERE company = $1 AND doc_type = $2"  # 임베딩을 호출하지 않고 데이터베이스가 직접 셉니다
    return _ask_database(sql, company, doc_type)


def posting_to_chunk(posting, company):
    """공고 JSON 한 건을 청크 한 개로 바꿉니다. 문서 종류는 공고, 쪽은 0입니다."""
    lines = [
        "직무: " + str(posting["role"]),
        "경력 구분: " + str(posting["career_level"]),
        "필수: " + "; ".join(posting["required"]),
        "우대: " + "; ".join(posting["preferred"]),
        "기술 스택: " + ", ".join(posting["tech_stack"]),
        "마감일: " + (posting["deadline"] or "없음"),
    ]
    metadata = {"company": company, "doc_type": "공고", "page": 0, "id": posting["role"]}
    return Document(page_content="\n".join(lines), metadata=metadata)
