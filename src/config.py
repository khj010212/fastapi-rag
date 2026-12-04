"""프로젝트 설정. PC마다 달라지는 값은 .env 파일에서 읽는다."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# 모델 (PC 사양에 따라 .env에서 바꾼다)
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:3b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")

# 경로
RAW_DIR = ROOT / "data" / "raw"
DB_DIR = ROOT / "chroma_db"
COLLECTION = "fastapi_docs"

# 제외할 문서: 배너, 번역 테스트 파일, 본문이 없는 껍데기 폴더
EXCLUDE_FILES = {"agent-banner.md", "translation-banner.md", "_llm-test.md"}
EXCLUDE_DIRS = {"about", "learn", "resources"}

# 청킹과 검색 설정 (5단계에서 바꿔가며 비교할 값들)
CHUNK_MAX = int(os.getenv("CHUNK_MAX", "1200"))
CHUNK_MIN = int(os.getenv("CHUNK_MIN", "200"))
TOP_K = int(os.getenv("TOP_K", "5"))

# 4단계: 답변 생성 설정
LLM_NUM_CTX = int(os.getenv("LLM_NUM_CTX", "4096"))
MAX_CONTEXT_CHARS = int(os.getenv("MAX_CONTEXT_CHARS", "4000"))
# 1위 거리가 이 값보다 크면 LLM을 부르지 않고 "모른다"고 답한다. 0이면 기능 끔
MAX_DISTANCE = float(os.getenv("MAX_DISTANCE", "0"))
