"""저장된 벡터DB에서 질문과 비슷한 청크가 잘 찾아지는지 확인한다.

실행: python src/search_test.py 요청 본문은 어떻게 받나요?
"""
import sys

import chromadb
import ollama

from config import COLLECTION, DB_DIR, EMBED_MODEL, TOP_K

query = " ".join(sys.argv[1:]) or "요청 본문은 어떻게 받나요?"

client = chromadb.PersistentClient(path=str(DB_DIR))
col = client.get_collection(COLLECTION)

q_vec = ollama.embed(model=EMBED_MODEL, input=[query])["embeddings"]
res = col.query(query_embeddings=q_vec, n_results=TOP_K)

print(f"질문: {query}\n")
for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
    print(f"[거리 {dist:.3f}] {meta['source']} | {meta['header']}")
    print("  " + doc[:200].replace("\n", " ") + "...\n")
