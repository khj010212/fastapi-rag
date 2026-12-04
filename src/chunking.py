"""마크다운 문서를 검색용 조각(청크)으로 자르는 모듈.

외부 라이브러리 없이 동작하도록 만들었다.
청킹 방식을 바꿔가며 실험할 때 이 파일만 고치면 된다.
"""
import re

# {* ../../docs_src/body/tutorial001.py hl[2] *} 처럼 코드 파일을 가리키는 줄
CODE_REF = re.compile(r"^\s*\{\*.*\*\}\s*$", re.MULTILINE)
# 제목 줄: #, ##, ### 만 분할 기준으로 사용 (#### 이하는 본문 취급)
HEADER = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
# 코드 블록 시작/끝 줄
FENCE = re.compile(r"^\s*(```|~~~)")


def clean(text: str) -> str:
    """코드 참조 줄을 지우고 연속된 빈 줄을 정리한다."""
    text = CODE_REF.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sections(text: str):
    """제목 기준으로 (제목 경로, 본문) 목록을 만든다.

    코드 블록 안의 '# 주석'을 제목으로 착각하지 않도록
    코드 블록 안에서는 제목 검사를 건너뛴다.
    제목 경로 예: "요청 본문 > Pydantic 모델 만들기"
    """
    sections, stack, lines, path = [], [], [], ""
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else HEADER.match(line)
        if m:
            body = "\n".join(lines).strip()
            if body:
                sections.append((path, body))
            level = len(m.group(1))
            stack = [(lv, t) for lv, t in stack if lv < level]
            stack.append((level, m.group(2)))
            path = " > ".join(t for _, t in stack)
            lines = []
        else:
            lines.append(line)
    body = "\n".join(lines).strip()
    if body:
        sections.append((path, body))
    return sections


def blocks(body: str):
    """본문을 빈 줄 기준 문단으로 나눈다. 코드 블록은 쪼개지 않는다."""
    out, cur, in_fence = [], [], False
    for line in body.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
        if not line.strip() and not in_fence:
            if cur:
                out.append("\n".join(cur))
                cur = []
        else:
            cur.append(line)
    if cur:
        out.append("\n".join(cur))
    return out


def pack(parts, max_chars: int):
    """문단들을 max_chars를 넘지 않게 차례대로 묶는다."""
    chunks, cur = [], ""
    for part in parts:
        if cur and len(cur) + len(part) + 2 > max_chars:
            chunks.append(cur)
            cur = part
        else:
            cur = f"{cur}\n\n{part}" if cur else part
    if cur:
        chunks.append(cur)
    return chunks


def chunk_markdown(text: str, source: str, max_chars: int = 1200, min_chars: int = 200):
    """문서 하나를 청크 목록으로 바꾼다.

    반환: [{"source": 파일 경로, "header": 제목 경로, "text": 본문}, ...]
    """
    merged = []
    for header, body in split_sections(clean(text)):
        # 너무 짧은 섹션은 앞 섹션에 붙인다 (짧은 조각은 검색에 방해가 됨)
        if merged and len(body) < min_chars:
            prev_header, prev_body = merged[-1]
            tail = f"{header}\n{body}" if header else body
            merged[-1] = (prev_header, f"{prev_body}\n\n{tail}")
        else:
            merged.append((header, body))

    chunks = []
    for header, body in merged:
        for piece in pack(blocks(body), max_chars):
            chunks.append({"source": source, "header": header or source, "text": piece})
    return chunks
