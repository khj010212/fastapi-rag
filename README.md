# FastAPI 문서 RAG

FastAPI 공식 문서(한국어판)를 근거로 질문에 답하고, **출처 문서와 제목을 함께 돌려주는** 로컬 RAG 프로젝트입니다. LLM과 임베딩은 모두 내 PC의 Ollama에서 돌아가며 외부 API를 쓰지 않습니다.

## 한눈에 보기

- **하는 일:** FastAPI 한국어 공식 문서 121개를 837개 청크로 나눠 벡터DB(Chroma)에 저장하고, 질문에 가장 관련 있는 청크를 찾아 로컬 LLM이 그 자료만 보고 답합니다. 답과 함께 출처 문서와 제목을 돌려줍니다.
- **스택:** Python 3.12, FastAPI, Ollama(qwen2.5:3b, bge-m3), ChromaDB. 외부 API 없이 내 PC에서만 돕니다.
- **평가:** 질문 28개로 9번 측정하고 비교했습니다. 최종 구성은 검색 Hit@5 91%, 답변 통과율 70~73%이며, 실패 원인과 한계까지 [평가 결과](#평가-결과-5단계)에 적었습니다.

평가 중 실제로 나온 답변 예시입니다.

```
질문: TestClient를 사용하려면 먼저 무엇을 설치해야 하나요?
답변: TestClient를 사용하려면 먼저 httpx를 설치해야 합니다.
출처: tutorial/testing.md (거리 0.317), tutorial/testing.md (0.359), advanced/testing-events.md (0.421) ...
```

문서에 없는 질문(예: "Django ORM은 어떻게 쓰나요?")에는 "제공된 문서에서 답을 찾을 수 없습니다."로 답하도록 했습니다. 다만 작은 모델이라 가끔 지어내기도 하며, 그 빈도(약 10~30%)를 평가 결과에 그대로 적었습니다.

## 진행 상황

| 단계 | 내용 | 상태 |
|---|---|---|
| 1 | 주제 정하기 (FastAPI 한국어 문서) | 완료 |
| 2 | 로컬 LLM 띄우기 (Ollama) | 완료 |
| 3 | 문서를 청킹, 임베딩해서 벡터DB에 저장 | 완료 |
| 4 | 질문 API | 완료 |
| 5 | 평가 질문 작성, 측정, 개선 실험 | 완료 (실험 9회, 아래 "평가 결과") |
| 6 | 정리하고 공개 | 완료 |

## 구조

```
질문 -> 임베딩(bge-m3) -> Chroma에서 비슷한 청크 top-k 검색
     -> "자료만 보고 답하라"는 프롬프트 + 청크 -> LLM(Ollama) -> 답변 + 출처
```

```
fastapi-rag/
├─ data/
│  ├─ raw/              # FastAPI 한국어 문서 md (직접 내려받아 넣음, git 제외)
│  └─ eval/
│     ├─ eval.csv           # 평가 질문 28개 (정답 문서, 채점용 키워드 포함)
│     └─ eval_template.csv  # 처음 만든 빈 템플릿
├─ eval/
│  └─ run_eval.py       # 평가 스크립트 (검색 정확도, 답변 통과율, 속도)
├─ src/
│  ├─ config.py         # 모델 이름, 경로, 청크 크기 등 설정 (.env에서 읽음)
│  ├─ inspect_docs.py   # 문서 점검 (폴더별 분량, 번역 여부 등)
│  ├─ chunking.py       # 마크다운을 제목 기준으로 청킹
│  ├─ ingest.py         # 청킹 -> 임베딩 -> Chroma 저장
│  ├─ search_test.py    # 검색만 시험 (LLM 없이)
│  ├─ retrieve.py       # 검색 함수
│  ├─ generate.py       # 프롬프트 + LLM 호출 (터미널에서도 실행 가능)
│  └─ api.py            # FastAPI 서버 (POST /ask)
├─ docs/                # 시작 가이드, 주제 후보
├─ .env.example
├─ requirements.txt
└─ README.md
```

## 처음부터 실행하는 방법 (Windows PowerShell)

### 0. 준비물

- Python 3.10~3.12 (`python --version`으로 확인)
- [Ollama](https://ollama.com) 설치 (설치 후 PowerShell을 새로 열기)
- Git (문서 내려받기용)

### 1. 가상환경과 패키지

```powershell
cd C:\Users\USER\fastapi-rag
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`Activate.ps1`이 "스크립트를 실행할 수 없습니다"로 막히면 한 번만 실행하세요.

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

프롬프트 앞에 `(.venv)`가 보이면 켜진 상태입니다. **터미널을 새로 열 때마다** `Activate.ps1`을 다시 실행해야 합니다.

### 2. 모델 받기

```powershell
ollama pull qwen2.5:3b
ollama pull bge-m3
ollama list
```

PC에 GPU 여유가 있으면 더 큰 모델로 바꿀 수 있습니다. 이때는 `.env`의 `LLM_MODEL`만 고치면 됩니다.

### 3. 설정 파일

```powershell
Copy-Item .env.example .env
```

`.env`의 `LLM_MODEL`, `EMBED_MODEL`이 위에서 받은 모델 이름과 같은지 확인하세요.

### 4. 문서 내려받기

```powershell
git clone --depth 1 --filter=blob:none --sparse https://github.com/fastapi/fastapi.git temp-fastapi
cd temp-fastapi
git sparse-checkout set docs/ko
cd ..
xcopy temp-fastapi\docs\ko\docs data\raw /E /I /Y
```

확인:

```powershell
(Get-ChildItem data\raw -Recurse -Filter *.md).Count
python src/inspect_docs.py
```

지난번에는 `.md` 파일이 127개였습니다(문서가 업데이트되면 달라질 수 있습니다). 복사가 끝나면 `temp-fastapi` 폴더는 지워도 됩니다.

### 5. 벡터DB 만들기 (처음 한 번)

```powershell
python src/ingest.py
```

문서 121개가 청크 837개로 나뉘어 저장됩니다. 임베딩에 **약 7~8분**이 걸렸고(PC 사양에 따라 다름), 끝나면 `chroma_db` 폴더가 생깁니다. `ingest.py`는 실행할 때마다 DB를 지우고 처음부터 다시 만듭니다. 청킹 설정을 바꿨을 때만 다시 실행하세요.

### 6. 확인하기

검색만 시험 (LLM 없이):

```powershell
python src/search_test.py 요청 본문은 어떻게 받나요?
```

답변 생성까지 시험 (터미널):

```powershell
python src/generate.py 요청 본문은 어떻게 받나요?
python src/generate.py Django ORM은 어떻게 쓰나요?
```

### 7. API 서버 켜기

```powershell
uvicorn api:app --app-dir src
```

- 브라우저에서 http://127.0.0.1:8000/docs 를 열고 `POST /ask` > Try it out > Execute
- 끄려면 `Ctrl+C`

요청과 응답 예시:

```json
{ "question": "요청 본문은 어떻게 받나요?", "top_k": 4 }
```

```json
{
  "answer": "요청 본문은 ... Pydantic 모델을 사용하여 받습니다.",
  "sources": [
    { "source": "tutorial/body.md", "header": "요청 본문 { #request-body }", "distance": 0.3025 }
  ],
  "model": "qwen2.5:3b",
  "retrieval_ms": 388,
  "generation_ms": 3562
}
```

`top_k`는 생략해도 됩니다(기본 5, 허용 범위 1~10). 문서에 근거가 없으면 `answer`가 "제공된 문서에서 답을 찾을 수 없습니다."이고 `sources`는 빈 목록입니다.

## 평가하기 (5단계)

`data/eval/eval.csv`의 질문 28개(직접 9, 바꿔 말하기 7, 설명 3, 여러 문서 종합 3, 문서에 없음 6)를 자동으로 돌립니다. 가상환경이 켜져 있고 `ingest.py`로 DB를 만든 뒤에 실행하세요. Ollama 앱도 켜져 있어야 합니다.

```powershell
python eval/run_eval.py --label v1-baseline
```

| 옵션 | 설명 |
|---|---|
| `--label 이름` | 결과 파일 이름에 붙임. 실험마다 바꿔서 비교 (예: `v1-baseline`, `v2-chunk800`) |
| `--no-generate` | 검색만 평가. LLM을 부르지 않아 빠름 (청크 크기 실험용) |
| `--repeat 3` | 질문마다 답변을 3번 생성해서 평균과 최소~최대를 냄 (답이 매번 조금 달라서) |
| `--limit 5` | 앞에서 5개만 시험 |

결과는 `eval/results/`에 3개 파일로 저장됩니다. `.md`는 README에 붙일 요약 표, `.csv`는 질문별 상세(실패 원인 분석용), `.json`은 원본입니다.

측정 항목:
- **Hit@k**: 정답 문서가 검색 상위 k개 청크 안에 있는 비율. **MRR**은 정답 문서가 몇 위에 나왔는지를 반영한 점수
- **답변 통과율**: 답에 `answer_keywords`의 핵심 단어가 들어 있고 "모른다"고 하지 않은 비율 (자동 채점이라 문장이 맞는지까지는 못 봄)
- **올바른 거절 / 잘못된 거절**: 문서에 없는 질문에 "모른다"고 답한 비율 / 답이 있는데 "모른다"고 한 비율
- **1위 거리 표**: 답 있는 질문과 없는 질문의 1위 거리 범위. `MAX_DISTANCE`를 정할 때 참고

실험할 때는 한 번에 하나만 바꾸고(`.env`의 `CHUNK_MAX` 등), 바꾼 뒤 `ingest.py`를 다시 돌린 다음 라벨을 바꿔서 평가하세요. 결과 표에는 어느 컴퓨터와 모델로 측정했는지가 자동으로 기록됩니다.

## 다음에 PC를 다시 켰을 때

벡터DB(`chroma_db`)는 남아 있으므로 `ingest.py`를 다시 돌릴 필요가 없습니다.

```powershell
cd C:\Users\USER\fastapi-rag
.venv\Scripts\Activate.ps1
uvicorn api:app --app-dir src
```

Ollama 앱이 실행 중이어야 합니다(작업 표시줄 트레이 아이콘 확인).

## 설정 값 (`.env`)

| 이름 | 기본값 | 설명 |
|---|---|---|
| `LLM_MODEL` | `qwen2.5:3b` | 답변을 만드는 모델 |
| `EMBED_MODEL` | `bge-m3` | 검색용 임베딩 모델 (바꾸면 `ingest.py`를 다시 실행) |
| `CHUNK_MAX` | `1200` | 청크 최대 글자 수 (바꾸면 `ingest.py`를 다시 실행) |
| `CHUNK_MIN` | `200` | 이보다 짧은 섹션은 앞 섹션에 합침 (바꾸면 다시 실행) |
| `TOP_K` | `5` | 검색할 청크 수 |
| `LLM_NUM_CTX` | `4096` | LLM이 한 번에 읽는 길이(토큰) |
| `MAX_CONTEXT_CHARS` | `4000` | LLM에 넘기는 자료의 최대 글자 수 |
| `QUERY_REWRITE` | `0` | 1이면 질문을 검색어로 다시 써서 함께 검색 (실험, 효과 없어 기본 꺼짐) |
| `MAX_DISTANCE` | `0` | 1위 거리가 이 값보다 크면 LLM을 부르지 않고 "모른다"고 답함. 0이면 꺼짐 |

## 문제가 생겼을 때

| 증상 | 확인할 것 |
|---|---|
| `can't open file ... src\xxx.py` | 해당 파일이 `src` 폴더에 있는지 `dir src`로 확인 |
| `No module named 'ollama'` 등 | 가상환경이 켜져 있는지(`(.venv)` 표시), `pip install -r requirements.txt` 실행 |
| `ollama` 명령어를 못 찾음 | PowerShell을 새로 열기. 그래도 안 되면 PC 재시작 |
| 연결 오류, 503 응답 | Ollama 앱이 켜져 있는지 확인 |
| `model not found` | `ollama list`의 이름과 `.env`의 모델 이름이 같은지 확인 |
| `Collection ... does not exist` | `python src/ingest.py`를 아직 안 돌린 상태 |
| 답이 중국어로 나옴 | 작은 모델에서 생기는 현상. 시스템 프롬프트로 줄였지만 모델을 키우면 더 안정적 |
| 첫 질문만 느림 | 모델을 메모리에 올리는 시간. 두 번째부터 빨라짐 |

## 평가 결과 (5단계)

질문 28개(답이 있는 22개 + 문서에 없는 6개)로 측정했습니다. 모든 답변 지표는 질문마다 3번씩 돌린 평균입니다. 답변 모델은 qwen2.5:3b(v1.4는 7B, v5는 재작성만 7B), 임베딩은 bge-m3이며 사용자 PC 기준입니다.

| 실험 | 바꾼 것 | 정답 단어가<br>컨텍스트에 있음 | 답변<br>통과율 | 올바른<br>거절 | 비고 |
|---|---|---|---|---|---|
| v1.1-baseline | TOP_K=4 (출발점) | 77% | 64% | 100% | 같은 설정 3회 측정: 64, 59, 61% |
| v1.2-topk5 | TOP_K=5 | 82% | 71% | 83% | #11이 개선, #28 Heroku 환각 발생 |
| v1.3-prompt | 프롬프트 규칙 2·5 추가 | 82% | 73% | 89% | 이 구성을 최종으로 채택 |
| v1.4-qwen7b | 모델을 7B로 | 82% | 77% | 83% | 생성이 1.6배 느림, 환각은 그대로 |
| v1.5-ctx6000 | 컨텍스트 6000자, num_ctx 8192 | 82% | 68% | 89% | 잘못된 거절 9%, 폐기 |
| v2.1-chunkmin400 | 짧은 청크를 400자까지 합침 | **91%** | 73% | 61% | 검색은 좋아졌으나 환각 증가 |
| **v3-final** | v1.3 구성으로 복구 후 재측정 | 82% | **70%** | 72% | 최종 수치 |
| v4 / v4b | 질문 다시 쓰기 켜기 (3B, 2회 측정) | 80~82% | 71~74% | 78~83% | Hit@5 95%지만 Hit@1·MRR 하락, 목표 질문 3건 그대로. 기본값 꺼짐 |
| v5-rewrite7b | 재작성만 7B로 (답변은 3B) | 86% | 64% | 78% | #12, #17은 풀렸지만 #11, #13이 검색에서 사라지고 통과율 최저 |

최종 구성: 청크 200~1200자(837개), `TOP_K=5`, v1.3 프롬프트, qwen2.5:3b. 검색은 Hit@1 77%, Hit@3 82%, Hit@5 91%, MRR 0.81입니다. 응답 시간 중앙값은 약 0.5초(검색 20ms)입니다.

### 알게 된 점

- **측정마다 값이 흔들립니다.** 같은 설정을 다시 돌리면 통과율이 ±3%p, 거절은 70~90% 사이에서 움직입니다(거절 질문이 6개뿐이라 한 질문이 17%p). 5%p보다 작은 차이는 개선이라 부르지 않았습니다. v1.3 → v3-final의 하락(73 → 70%, 89 → 72%)이 그 예입니다.
- **검색이 좋아져도 통과율은 오르지 않았습니다.** v2.1은 컨텍스트 지표를 82%에서 91%로 올렸지만 통과율은 그대로였고, 문서에 없는 질문에는 더 자주 지어냈습니다(61%). 작은 모델이 그럴듯한 자료를 받으면 거절하지 못합니다.
- **모델을 키워도 환각은 안 줄었습니다.** 7B는 통과율이 +4%p였지만 Django 질문에서 새로 환각했습니다.
- **자료를 길게 주면 오히려 나빠집니다.** v1.5는 정답 단어가 컨텍스트에 있는 비율이 그대로인데 통과율이 떨어졌습니다. 4000자 제한이 정답을 잘라내고 있지 않다는 확인이기도 합니다.
- **질문 다시 쓰기도 목표 질문을 풀지 못했습니다.** LLM이 질문을 문서 용어 중심의 검색어로 바꿔 원래 질문과 함께 검색하게 했더니 Hit@5가 91%에서 95%로 올랐지만, 그 한 문항은 정답 라벨이 불완전한 질문(#7)이었습니다. 반면 1위였던 정답이 2위로 밀리는 경우가 생겨 Hit@1(77%에서 68~73%)과 MRR이 내려갔고, 바꿔 말한 질문 3건(#12, #13, #17)은 그대로였습니다. 질문별 재작성 결과를 보면 원인은 3B 모델이 FastAPI 용어를 모른다는 점이었습니다. `TestClient`를 `pytest fastapi`로 바꿔 핵심어를 잃거나, 없는 클래스(`AsyncBackgroundTask`)와 낡은 API(`app.on_startup`)를 지어내고, 중국어가 섞이거나 같은 말을 되풀이했습니다. 응답 시간 비용은 약 70ms로 작았습니다. `QUERY_REWRITE=1`로 켤 수 있지만 기본은 꺼 둡니다. 재작성을 7B로 시켜 보니(`REWRITE_MODEL=qwen2.5:7b`) 목표였던 #12는 5위에서 1위로, #17은 못 찾음에서 4위로 올랐고 컨텍스트 지표도 86%로 올랐습니다. 그러나 #11, #13은 오히려 검색에서 사라졌고 통과율은 64%로 가장 낮았으며 검색 시간도 20ms에서 약 120ms로 늘었습니다. 다시 쓴 검색어가 원래 질문의 좋은 결과를 밀어내는 경우가 있어서, 이 평가셋에서는 꺼 두는 쪽이 낫다고 판단했습니다.
- **거리 기준(`MAX_DISTANCE`)으로는 거절을 가르지 못합니다.** 문서에 없는 질문의 거리(0.36~0.49)가 답이 있는 질문의 거리(0.24~0.43)와 겹칩니다. 평가 질문 기준으로 정답을 막지 않는 값은 0.44이고 이득은 질문 하나뿐이라서 기본값(꺼짐)으로 두었습니다.
- **채점의 한계를 두 번 발견했습니다.** 처음 baseline에서 "모른다"를 정해진 문장으로만 인정해서, 돌려 말한 거절이 환각으로 잘못 집계됐습니다(`is_refusal()`로 수정). 정답 문서 라벨 3개(#7, #15, #20)도 불완전해서 baseline 측정 뒤에 고쳤습니다(v1.1). 평가셋을 만든 사람과 고친 사람이 같고 28개로 작다는 점도 한계입니다.

### 남은 한계

- **바꿔 말한 질문**(#12, #13, #17)은 질문의 말과 문서의 말이 달라 정답 구간이 상위 5개에 안 듭니다. 청킹 변경과 질문 다시 쓰기(3B, 7B)로는 안정적으로 풀리지 않았습니다.
- **모델이 자료를 읽고도 틀리는 경우**(#1 `add_task` 누락, #2, #15, #18)가 통과율 손실의 큰 부분입니다. 컨텍스트에 정답 단어가 있는 질문(82%)과 통과율(70~73%)의 차이가 이 몫입니다.
- 문서에 없는 질문 중 속도 제한, Heroku 등은 가끔 일반 지식으로 지어냅니다.
- 자동 채점은 핵심 단어 포함 여부만 봅니다. 문장이 맞는지까지는 확인하지 못합니다.

### 시도하지 못한 것

제목의 `{ #...}` 앵커 제거, 청크 최대 크기 비교(800, 2000), 코드 예제(`docs_src`) 포함, 리랭커(검색 결과를 다시 정렬하는 모델), 원래 질문과 재작성 결과를 합치는 다른 방식.

## 출처와 라이선스

문서 원본은 [fastapi/fastapi](https://github.com/fastapi/fastapi) 저장소의 `docs/ko/docs/`이며, 그 저장소는 MIT 라이선스(Copyright (c) 2018 Sebastián Ramírez)입니다. 이 저장소에는 원본 문서를 포함하지 않고, 내려받는 방법만 안내합니다(위 4번). 이 프로젝트의 코드는 MIT 라이선스입니다(`LICENSE` 참조).
