"""5단계: 평가 스크립트.

data/eval/eval.csv의 질문을 하나씩 돌려서 아래를 측정한다.
  - 검색: 정답 문서가 상위 k개 청크 안에 있는지 (Hit@k, Recall@k, MRR)
  - 답변: 답에 핵심 단어가 들어 있는지, 근거 없는 질문에 "모른다"고 답하는지
  - 속도: 검색/생성 시간

실행 (프로젝트 폴더에서, 가상환경을 켠 상태로):
  python eval/run_eval.py --label v1-baseline            # 전체 (검색 + 답변 생성)
  python eval/run_eval.py --label v1-chunk800 --no-generate   # 검색만 (빠름, 청크 실험용)
  python eval/run_eval.py --label v1-baseline --repeat 3 # 답변을 3번씩 돌려 평균

결과는 eval/results/ 에 저장된다 (요약 .md, 질문별 .csv, 원본 .json).
"""
import argparse
import csv
import json
import platform
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402
from generate import ask, is_refusal  # noqa: E402
from retrieve import _get_collection, retrieve, rewrite_query  # noqa: E402

EVAL_CSV = ROOT / "data" / "eval" / "eval.csv"
OUT_DIR = ROOT / "eval" / "results"
NEG_TYPE = "문서에 없음"  # 문서에 근거가 없는 질문


# ---------------------------------------------------------------- 채점 도구
def load_questions(limit=None):
    with EVAL_CSV.open(encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if (r.get("question") or "").strip()]
    return rows[:limit] if limit else rows


def keyword_pass(answer: str, spec: str):
    """spec 예: 'A;B|C' -> A도 있고, B 또는 C도 있어야 통과. 대소문자는 무시한다."""
    if not spec.strip():
        return None
    low = answer.lower()
    return all(
        any(alt.strip().lower() in low for alt in group.split("|") if alt.strip())
        for group in spec.split(";")
        if group.strip()
    )


def retrieval_scores(gold_files, chunks, ks):
    """정답 문서가 몇 번째 청크에 처음 나왔는지, 정답 문서 중 몇 %가 상위 k개에 들었는지."""
    sources = [c["source"] for c in chunks]
    first = next((i + 1 for i, s in enumerate(sources) if s in gold_files), None)
    scores = {"first_rank": first, "rr": (1 / first) if first else 0.0}
    for k in ks:
        top = set(sources[:k])
        scores[f"hit@{k}"] = 1.0 if first and first <= k else 0.0
        scores[f"recall@{k}"] = len(top & gold_files) / len(gold_files)
    return scores


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def percentile(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round((len(xs) - 1) * p))]


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def num(x, digits=3):
    return "-" if x is None else f"{x:.{digits}f}"


# ---------------------------------------------------------------- 실행
def main():
    ap = argparse.ArgumentParser(description="RAG 평가")
    ap.add_argument("--label", default="run", help="결과 파일 이름에 붙일 이름 (예: v1-baseline)")
    ap.add_argument("--repeat", type=int, default=1, help="질문당 답변 생성 횟수 (평균 계산용)")
    ap.add_argument("--no-generate", action="store_true", help="검색만 평가 (LLM을 부르지 않음)")
    ap.add_argument("--limit", type=int, default=None, help="앞에서 N개 질문만 (시험용)")
    args = ap.parse_args()

    rows = load_questions(args.limit)
    if not rows:
        sys.exit(f"질문이 없습니다: {EVAL_CSV}")
    ks = sorted({1, 3, config.TOP_K, 5})
    kmax = max(ks)
    generate = not args.no_generate
    repeat = max(1, args.repeat) if generate else 0

    print(f"질문 {len(rows)}개 / 모델 {config.LLM_MODEL} / TOP_K {config.TOP_K} / "
          f"청크 {_get_collection().count()}개")

    if generate:
        print("워밍업 중 (첫 호출은 모델을 메모리에 올리느라 느려서 측정에서 뺍니다)...")
        ask("요청 본문은 어떻게 받나요?")

    results = []
    for i, row in enumerate(rows, 1):
        q = row["question"].strip()
        is_neg = row["question_type"] == NEG_TYPE
        gold = {f.strip() for f in row["source_file"].split(";") if f.strip()}

        chunks = retrieve(q, kmax)
        res = {
            "id": row["id"], "type": row["question_type"], "question": q, "is_neg": is_neg,
            "gold": sorted(gold),
            "retrieved": [{"source": c["source"], "header": c["header"], "distance": round(c["distance"], 4)}
                          for c in chunks],
            "top1_distance": chunks[0]["distance"] if chunks else None,
        }
        if config.QUERY_REWRITE:
            rewrite_query.cache_clear()  # 다시 쓰는 시간까지 재려고 캐시를 비운다
            t0 = time.perf_counter()
            res["rewrite"] = rewrite_query(q)
            res["rewrite_ms"] = round((time.perf_counter() - t0) * 1000)
        else:
            res["rewrite"], res["rewrite_ms"] = "", 0
        if not is_neg:
            res["retrieval"] = retrieval_scores(gold, chunks, ks)

        res["runs"] = []
        for _ in range(repeat):
            try:
                out = ask(q)
            except Exception as e:  # 시간 초과 등: 이 질문만 실패로 기록하고 계속한다
                print(f"      ! 오류: {type(e).__name__}: {str(e)[:80]}")
                out = {"answer": f"[오류] {type(e).__name__}", "context": "", "retrieval_ms": 0, "generation_ms": 0}
            refused = is_refusal(out["answer"])
            kw = row.get("answer_keywords", "")
            kp = None if is_neg else keyword_pass(out["answer"], kw)
            # 모델에게 준 글에 정답 단어가 있었나? (False면 검색/자르기 문제, True인데 kp가 False면 모델 문제)
            ch = None if is_neg else keyword_pass(out.get("context", ""), kw)
            res["runs"].append({
                "answer": out["answer"], "refused": refused, "keyword_pass": kp, "context_hit": ch,
                "correct": refused if is_neg else bool(kp) and not refused,
                "retrieval_ms": out["retrieval_ms"], "generation_ms": out["generation_ms"],
            })
        results.append(res)

        mark = ""
        if "retrieval" in res:
            r = res["retrieval"]["first_rank"]
            mark = f"검색 {'%d위' % r if r else '못 찾음'}"
        if res["runs"]:
            ok = sum(x["correct"] for x in res["runs"])
            mark += f" | 답변 {ok}/{len(res['runs'])} 통과"
        print(f"  [{i:>2}/{len(rows)}] ({row['question_type']}) {q[:36]}  {mark}")

    summary = summarize(results, ks, generate, repeat, args)
    save(results, summary, args.label, generate)


# ---------------------------------------------------------------- 요약
def summarize(results, ks, generate, repeat, args):
    pos = [r for r in results if not r["is_neg"]]
    neg = [r for r in results if r["is_neg"]]
    s = {"n_total": len(results), "n_answerable": len(pos), "n_negative": len(neg), "ks": ks}

    s["retrieval"] = {k: mean([r["retrieval"][f"hit@{k}"] for r in pos]) for k in ks}
    s["recall"] = {k: mean([r["retrieval"][f"recall@{k}"] for r in pos]) for k in ks}
    s["mrr"] = mean([r["retrieval"]["rr"] for r in pos])
    s["retrieval_by_type"] = {}
    for t in sorted({r["type"] for r in pos}):
        grp = [r for r in pos if r["type"] == t]
        s["retrieval_by_type"][t] = {"n": len(grp), **{k: mean([r["retrieval"][f"hit@{k}"] for r in grp]) for k in ks}}
    s["top1_distance"] = {
        "answerable": [r["top1_distance"] for r in pos],
        "negative": [r["top1_distance"] for r in neg],
    }

    if generate:
        def per_run(group, field):
            # 반복 횟수만큼 각각 정답률을 낸 뒤 평균/최소/최대를 낸다
            vals = [mean([1.0 if r["runs"][j][field] else 0.0 for r in group]) for j in range(repeat)]
            return {"mean": mean(vals), "min": min(vals), "max": max(vals)}

        s["context_hit"] = per_run([r for r in pos if r["runs"][0]["context_hit"] is not None], "context_hit") if pos else None
        s["answer_pass"] = per_run(pos, "correct") if pos else None
        s["false_refusal"] = per_run(pos, "refused") if pos else None
        s["correct_refusal"] = per_run(neg, "refused") if neg else None
        s["answer_by_type"] = {}
        for t in sorted({r["type"] for r in pos}):
            grp = [r for r in pos if r["type"] == t]
            s["answer_by_type"][t] = {"n": len(grp), **per_run(grp, "correct")}
        lat = [x["retrieval_ms"] + x["generation_ms"] + r.get("rewrite_ms", 0) for r in results for x in r["runs"]]
        gen = [x["generation_ms"] for r in results for x in r["runs"]]
        ret = [x["retrieval_ms"] + r.get("rewrite_ms", 0) for r in results for x in r["runs"]]
        s["latency_ms"] = {
            "retrieval_median": statistics.median(ret), "generation_median": statistics.median(gen),
            "total_median": statistics.median(lat), "total_p95": percentile(lat, 0.95),
        }
    return s


def markdown(s, args, generate, repeat):
    cfg = {
        "측정 시각": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "컴퓨터": f"{platform.system()} {platform.release()} / Python {platform.python_version()}",
        "LLM": config.LLM_MODEL, "임베딩": config.EMBED_MODEL,
        "청크 최대/최소": f"{config.CHUNK_MAX} / {config.CHUNK_MIN}자", "저장된 청크": _get_collection().count(),
        "TOP_K": config.TOP_K, "질문 다시 쓰기": "켜짐" if config.QUERY_REWRITE else "꺼짐", "MAX_DISTANCE": config.MAX_DISTANCE,
        "질문 수": f"{s['n_total']}개 (답 있음 {s['n_answerable']}, 문서에 없음 {s['n_negative']})",
        "답변 반복": f"{repeat}회" if generate else "답변 생성 안 함",
    }
    L = [f"# 평가 결과: {args.label}", "", "| 항목 | 값 |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in cfg.items()]

    L += ["", "## 검색 (답이 있는 질문만)", "", "| 지표 | " + " | ".join(f"k={k}" for k in s["ks"]) + " |",
          "|---|" + "---|" * len(s["ks"]),
          "| Hit@k (정답 문서가 상위 k개 안에 있는 비율) | " + " | ".join(pct(s["retrieval"][k]) for k in s["ks"]) + " |",
          "| Recall@k (정답 문서 중 상위 k개에 든 비율) | " + " | ".join(pct(s["recall"][k]) for k in s["ks"]) + " |",
          "", f"MRR: {num(s['mrr'])} (정답 문서가 1위면 1, 2위면 0.5)", "",
          "| 질문 유형 | 개수 | " + " | ".join(f"Hit@{k}" for k in s["ks"]) + " |", "|---|---|" + "---|" * len(s["ks"])]
    for t, v in s["retrieval_by_type"].items():
        L.append(f"| {t} | {v['n']} | " + " | ".join(pct(v[k]) for k in s["ks"]) + " |")

    d_pos, d_neg = s["top1_distance"]["answerable"], s["top1_distance"]["negative"]
    L += ["", "## 1위 거리 (MAX_DISTANCE 정할 때 참고)", "", "| 구분 | 최소 | 평균 | 최대 |", "|---|---|---|---|"]
    for name, d in (("답 있는 질문", d_pos), ("문서에 없는 질문", d_neg)):
        d = [x for x in d if x is not None]
        L.append(f"| {name} | {num(min(d)) if d else '-'} | {num(mean(d))} | {num(max(d)) if d else '-'} |")
    if d_pos and d_neg:
        gap = min(d_neg) - max(d_pos)
        L += ["", ("두 구간이 겹치지 않아서 그 사이 값을 MAX_DISTANCE로 쓸 수 있다." if gap > 0 else
                   "두 구간이 겹쳐서 거리 기준만으로는 완전히 가를 수 없다. 프롬프트의 \"모른다\" 규칙과 함께 써야 한다.")]

    if generate:
        def fmt(v):
            if v is None:
                return "-"
            return pct(v["mean"]) if repeat == 1 else f"{pct(v['mean'])} ({pct(v['min'])}~{pct(v['max'])})"
        L += ["", "## 답변", "", "| 지표 | 값 |", "|---|---|",
              f"| 답변 통과율 (답 있는 질문: 핵심 단어 포함 + 거절 안 함) | {fmt(s['answer_pass'])} |",
              f"| 컨텍스트에 정답 단어 있음 (모델에 준 글 기준, 검색 품질) | {fmt(s['context_hit'])} |",
              f"| 잘못된 거절 (답이 있는데 \"모른다\") | {fmt(s['false_refusal'])} |",
              f"| 올바른 거절 (문서에 없는 질문에 \"모른다\") | {fmt(s['correct_refusal'])} |", "",
              "| 질문 유형 | 개수 | 답변 통과율 |", "|---|---|---|"]
        for t, v in s["answer_by_type"].items():
            L.append(f"| {t} | {v['n']} | {fmt(v)} |")
        lt = s["latency_ms"]
        L += ["", "## 속도 (워밍업 제외)", "", "| 구간 | 중앙값 |", "|---|---|",
              f"| 검색 | {lt['retrieval_median']:.0f}ms |", f"| 생성 | {lt['generation_median']:.0f}ms |",
              f"| 전체 | {lt['total_median']:.0f}ms (95%는 {lt['total_p95']:.0f}ms 이하) |"]
        L += ["", "답변 통과율은 `answer_keywords`의 단어가 답에 들어 있는지만 보는 자동 채점이라서, "
                  "문장이 맞는지까지는 확인하지 못한다. 실패한 질문은 질문별 CSV에서 직접 읽어 본다."]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- 저장
def save(results, s, label, generate):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    base = OUT_DIR / f"{stamp}_{label}"  # 라벨에 점(.)이 있어도 안 잘리게 with_suffix 대신 문자열을 붙인다
    repeat = len(results[0]["runs"]) if generate and results else 0

    md = markdown(s, argparse.Namespace(label=label), generate, repeat)
    Path(f"{base}.md").write_text(md, encoding="utf-8")

    with Path(f"{base}.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "유형", "질문", "정답문서", "정답문서_순위", "상위검색결과", "1위거리",
                    "상위헤더", "재작성질문", "답변", "거절", "핵심단어통과", "컨텍스트에단어", "통과", "검색ms", "생성ms"])
        for r in results:
            ret = " | ".join(f"{x['source']}({x['distance']})" for x in r["retrieved"])
            rank = "" if r["is_neg"] else (r["retrieval"]["first_rank"] or "못 찾음")
            hdr = " | ".join(f"{x['header']}" for x in r["retrieved"])
            runs = r["runs"] or [{}]
            for x in runs:
                w.writerow([r["id"], r["type"], r["question"], "; ".join(r["gold"]), rank, ret,
                            round(r["top1_distance"], 4) if r["top1_distance"] is not None else "",
                            hdr, r.get("rewrite", ""), x.get("answer", ""), x.get("refused", ""), x.get("keyword_pass", ""),
                            x.get("context_hit", ""), x.get("correct", ""), x.get("retrieval_ms", ""), x.get("generation_ms", "")])

    Path(f"{base}.json").write_text(
        json.dumps({"label": label, "summary": s, "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8")

    print("\n" + md)
    print(f"저장: {Path(f'{base}.md')}\n      {Path(f'{base}.csv')}\n      {Path(f'{base}.json')}")


if __name__ == "__main__":
    main()
