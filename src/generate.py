"""검색된 청크를 근거로 LLM이 답하게 한다.

터미널에서 바로 시험: python src/generate.py 요청 본문은 어떻게 받나요?
"""
import sys
import time

import ollama

from config import LLM_MODEL, LLM_NUM_CTX, MAX_CONTEXT_CHARS, MAX_DISTANCE, TOP_K
from retrieve import retrieve

# 응답이 오래 안 오면 멈춘 채 기다리지 않고 오류로 처리한다 (초)
_client = ollama.Client(timeout=120)

NO_ANSWER = "제공된 문서에서 답을 찾을 수 없습니다."

_REFUSAL_HINTS = ("없습니다", "없어요", "찾을 수 없", "찾지 못", "언급되어 있지 않", "나와 있지 않", "포함되어 있지 않")


def is_refusal(answer: str) -> bool:
    """답이 "문서에 없다"는 거절인지 판단한다.

    모델이 정해 준 문장을 그대로 쓰지 않고 "제공된 문서에서 ○○ 정보는 없습니다"처럼
    돌려 말하는 경우가 많아서, 시작 문구 + 부정 표현으로 느슨하게 본다.
    """
    a = answer.strip()
    if a.startswith(NO_ANSWER):
        return True
    return a.startswith("제공된 문서") and any(h in a for h in _REFUSAL_HINTS)


SYSTEM_PROMPT = f"""당신은 FastAPI 공식 문서(한국어판)를 근거로 답하는 도우미입니다.

규칙:
1. [자료]에 있는 내용만 사용해서 답하세요. 자료에 없는 내용은 추측하거나 지어내지 마세요. 당신이 원래 알고 있는 지식으로 보충하지 마세요.
2. 질문에 나온 서비스, 도구, 기술 이름이 [자료]에 없거나, 자료가 질문과 직접 관련이 없으면 다른 말 없이 정확히 이렇게만 답하세요: {NO_ANSWER}
3. 반드시 한국어로만 답하세요. 중국어나 영어 문장으로 답하지 마세요. 코드와 고유명사는 원문 그대로 둡니다.
4. 간결하게 답하세요. 자료에 코드가 있을 때만 그 코드를 인용하세요.
5. 질문이 명령어, 옵션, 클래스, 메서드, 패키지 이름을 물으면 [자료]에 나온 이름을 그대로 쓰세요.
"""


def fit_context(chunks, max_chars: int = MAX_CONTEXT_CHARS):
    """청크를 앞에서부터 담되, 전체 글자 수가 max_chars를 넘지 않게 자른다.

    프롬프트가 모델의 컨텍스트 길이를 넘으면 앞부분(규칙이 있는 system 메시지)이
    조용히 잘려 나갈 수 있어서, 보내기 전에 길이를 제한한다.
    """
    used, total = [], 0
    for c in chunks:
        remaining = max_chars - total
        if remaining <= 0:
            break
        text = c["text"][:remaining]
        used.append({**c, "text": text})
        total += len(text)
    return used


def build_messages(question: str, chunks):
    """LLM에게 보낼 대화 메시지(system + user)를 만든다."""
    context = "\n\n".join(f"[{i}] {c['text']}" for i, c in enumerate(chunks, 1))
    user = f"[자료]\n{context}\n\n[질문]\n{question}"
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def ask(question: str, top_k=None):
    """질문 하나에 대해 검색 -> 답변 생성까지 수행한다."""
    t0 = time.perf_counter()
    chunks = retrieve(question, top_k or TOP_K)
    t1 = time.perf_counter()

    used_chunks = []
    sources = [
        {"source": c["source"], "header": c["header"], "distance": round(c["distance"], 4)}
        for c in chunks
    ]

    # 1위 거리가 너무 멀면 LLM을 부르지 않고 바로 "모른다"고 답한다 (MAX_DISTANCE=0이면 꺼짐)
    if not chunks or (MAX_DISTANCE > 0 and chunks[0]["distance"] > MAX_DISTANCE):
        answer = NO_ANSWER
    else:
        used_chunks = fit_context(chunks)
        res = _client.chat(
            model=LLM_MODEL,
            messages=build_messages(question, used_chunks),
            options={"temperature": 0.2, "num_ctx": LLM_NUM_CTX},
        )
        answer = res["message"]["content"].strip()
    t2 = time.perf_counter()

    # 모른다고 답했다면 출처를 보여주는 것이 오히려 오해를 부르므로 비운다
    refused = is_refusal(answer)
    if refused:
        sources = []

    return {
        "answer": answer,
        "refused": refused,
        "context": "\n".join(c["text"] for c in used_chunks),  # 평가용: 실제로 모델에 준 글
        "sources": sources,
        "model": LLM_MODEL,
        "retrieval_ms": round((t1 - t0) * 1000),
        "generation_ms": round((t2 - t1) * 1000),
    }


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "요청 본문은 어떻게 받나요?"
    out = ask(q)
    print(f"질문: {q}\n")
    print(f"답변:\n{out['answer']}\n")
    print("출처:")
    for s in out["sources"]:
        print(f"  [거리 {s['distance']}] {s['source']} | {s['header']}")
    print(f"\n검색 {out['retrieval_ms']}ms, 생성 {out['generation_ms']}ms, 모델 {out['model']}")
