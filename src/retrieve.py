"""질문과 비슷한 청크를 벡터DB에서 찾는다."""
import chromadb
import ollama

from config import COLLECTION, DB_DIR, EMBED_MODEL, TOP_K

_collection = None


def _get_collection():
    """벡터DB 연결은 처음 한 번만 만들고 계속 재사용한다."""
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=str(DB_DIR))
        _collection = client.get_collection(COLLECTION)
    return _collection


def retrieve(query: str, top_k: int = TOP_K):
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
