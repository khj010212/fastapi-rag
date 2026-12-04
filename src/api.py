"""4단계: 질문 API 서버.

실행: uvicorn api:app --app-dir src
문서(브라우저): http://127.0.0.1:8000/docs
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from generate import ask

app = FastAPI(
    title="FastAPI 문서 RAG",
    description="FastAPI 한국어 문서를 근거로 답하는 질문 API",
)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="질문")
    top_k: int | None = Field(None, ge=1, le=10, description="검색할 청크 수 (생략하면 기본값)")


class Source(BaseModel):
    source: str
    header: str
    distance: float


class AskResponse(BaseModel):
    answer: str
    sources: list[Source]
    model: str
    retrieval_ms: int
    generation_ms: int


@app.get("/health")
def health():
    return {"status": "ok"}


# async def가 아니라 def로 만든 이유: 안에서 부르는 검색과 LLM 호출이 끝날 때까지
# 기다리는 동기 코드라서, async def로 쓰면 그동안 서버 전체가 멈춘다.
# def로 쓰면 FastAPI가 별도 스레드에서 실행해 준다.
@app.post("/ask", response_model=AskResponse)
def ask_endpoint(req: AskRequest):
    if not req.question.strip():
        raise HTTPException(status_code=422, detail="질문이 비어 있습니다.")
    try:
        return ask(req.question, req.top_k)
    except ConnectionError:
        raise HTTPException(
            status_code=503,
            detail="Ollama에 연결할 수 없습니다. Ollama 앱이 실행 중인지 확인하세요.",
        )
