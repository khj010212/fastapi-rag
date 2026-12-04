"""3단계: 문서 읽기 -> 청킹 -> 임베딩 -> Chroma 저장.

실행: python src/ingest.py
같은 명령을 다시 실행하면 DB를 지우고 처음부터 다시 만든다.
"""
import time

import chromadb
import ollama

from chunking import chunk_markdown
from config import (
    CHUNK_MAX,
    CHUNK_MIN,
    COLLECTION,
    DB_DIR,
    EMBED_MODEL,
    EXCLUDE_DIRS,
    EXCLUDE_FILES,
    RAW_DIR,
)

BATCH = 16  # 한 번에 임베딩할 청크 수


def load_files():
    files = []
    for p in sorted(RAW_DIR.rglob("*.md")):
        rel = p.relative_to(RAW_DIR)
        if p.name in EXCLUDE_FILES:
            continue
        if len(rel.parts) > 1 and rel.parts[0] in EXCLUDE_DIRS:
            continue
        files.append(p)
    return files


def build_chunks(files):
    chunks = []
    for p in files:
        source = p.relative_to(RAW_DIR).as_posix()
        text = p.read_text(encoding="utf-8")
        for i, c in enumerate(chunk_markdown(text, source, CHUNK_MAX, CHUNK_MIN)):
            c["id"] = f"{source}::{i}"
            # 검색 품질을 위해 문서 경로와 제목을 본문 앞에 붙여서 저장한다
            c["doc"] = f"[{source}] {c['header']}\n{c['text']}"
            chunks.append(c)
    return chunks


def main():
    files = load_files()
    chunks = build_chunks(files)
    lengths = [len(c["text"]) for c in chunks]
    print(f"문서 {len(files)}개 -> 청크 {len(chunks)}개")
    print(f"청크 길이: 평균 {sum(lengths) // len(lengths)}자, 최대 {max(lengths)}자, 최소 {min(lengths)}자")

    client = chromadb.PersistentClient(path=str(DB_DIR))
    try:
        client.delete_collection(COLLECTION)
    except Exception:
        pass  # 처음 실행이면 지울 컬렉션이 없다
    col = client.create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

    start = time.time()
    for i in range(0, len(chunks), BATCH):
        batch = chunks[i : i + BATCH]
        docs = [c["doc"] for c in batch]
        embeddings = ollama.embed(model=EMBED_MODEL, input=docs)["embeddings"]
        col.add(
            ids=[c["id"] for c in batch],
            documents=docs,
            embeddings=embeddings,
            metadatas=[{"source": c["source"], "header": c["header"]} for c in batch],
        )
        done = min(i + BATCH, len(chunks))
        print(f"  {done}/{len(chunks)} 저장 ({time.time() - start:.0f}초 경과)")

    print(f"\n완료. 저장된 청크 수: {col.count()}")


if __name__ == "__main__":
    main()
