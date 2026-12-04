"""질문과 비슷한 청크를 벡터DB에서 찾는다."""
from functools import lru_cache

import chromadb
import ollama

from config import COLLECTION, DB_DIR, EMBED_MODEL, LLM_NUM_CTX, QUERY_REWRITE, REWRITE_MODEL, TOP_K

_collection = None


def _get_collection():
    """벡터DB 연결은 처음 한 번만 만들고 계속 재사용한다."""
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=str(DB_DIR))
        _collection = client.get_collection(COLLECTION)
    return _collection


def _search(query: str, top_k: int):
    """질문과 가까운 청크 top_k개를 가까운 순서로 돌려준다.

    반환: [{"source": 파일 경로, "header": 제목 경로,
            "text": 청크 본문(경로와 제목 포함), "distance": 거리}, ...]
    """
    vec = ollama.embed(model=EMBED_MODEL, input=[query])["embeddings"]
    res = _get_collection().query(query_embeddings=vec, n_results=top_k)
    return [
        {"source": meta["source"], "header": meta["header"], "text": doc, "distance": dist}
        for doc, meta, dist in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0]
        )
    ]


REWRITE_PROMPT = """당신은 FastAPI 공식 문서에서 자료를 찾는 검색어를 만드는 도우미입니다.
사용자의 질문을 문서에서 찾기 좋은 검색어로 바꿔 쓰세요.

규칙:
1. 문서에 실제로 쓰이는 용어를 넣으세요. 클래스, 명령어, 옵션 이름은 영문 그대로 씁니다.
2. 한 줄, 키워드 나열로만 답하세요. 설명이나 문장은 쓰지 마세요.
3. 질문에 없는 새 주제를 만들지 마세요.

예시:
질문: 파일을 올리는 기능은 어떻게 만드나요?
검색어: UploadFile File 파일 업로드 form data
질문: 실시간으로 메시지를 주고받으려면?
검색어: WebSocket 연결 메시지 송수신
"""


@lru_cache(maxsize=512)
def rewrite_query(question: str) -> str:
    """질문을 문서 용어 중심의 검색어로 바꾼다. 실패하면 빈 문자열을 돌려준다(원래 질문만 쓰게 됨)."""
    try:
        res = ollama.chat(
            model=REWRITE_MODEL,
            messages=[
                {"role": "system", "content": REWRITE_PROMPT},
                {"role": "user", "content": f"질문: {question}\n검색어:"},
            ],
            options={"temperature": 0, "num_ctx": LLM_NUM_CTX},  # 생성과 같은 값이어야 모델이 다시 로딩되지 않는다
        )
        line = res["message"]["content"].strip().splitlines()[0] if res["message"]["content"].strip() else ""
        line = line.replace("검색어:", "").strip().strip("\"'`")
        return line[:100]
    except Exception:
        return ""


def retrieve(query: str, top_k: int = TOP_K):
    """질문과 가까운 청크 top_k개를 가까운 순서로 돌려준다.

    QUERY_REWRITE=1이면 다시 쓴 검색어로도 찾아서, 두 결과를 합쳐 거리가 가까운 순으로 top_k개를 고른다.
    반환: [{"source": 파일 경로, "header": 제목 경로,
            "text": 청크 본문(경로와 제목 포함), "distance": 거리}, ...]
    """
    found = _search(query, top_k)
    if not QUERY_REWRITE:
        return found
    rq = rewrite_query(query)
    if not rq or rq == query:
        return found
    best = {}
    for c in found + _search(rq, top_k):
        key = (c["source"], c["header"], c["text"])
        if key not in best or c["distance"] < best[key]["distance"]:
            best[key] = c
    return sorted(best.values(), key=lambda c: c["distance"])[:top_k]
