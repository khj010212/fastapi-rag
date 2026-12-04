"""data/raw 문서가 어떻게 생겼는지 점검하는 스크립트 (청킹 전에 한 번 실행).

실행: python src/inspect_docs.py
"""
from collections import defaultdict
from pathlib import Path
import re

RAW = Path("data/raw")
EXCLUDE = {"agent-banner.md", "translation-banner.md", "_llm-test.md"}

files = [p for p in RAW.rglob("*.md") if p.name not in EXCLUDE]
print(f"대상 파일: {len(files)}개\n")

folder_count = defaultdict(int)
folder_size = defaultdict(int)
low_korean = []
docs_src_files = 0
sizes = []

for p in files:
    text = p.read_text(encoding="utf-8")
    rel = p.relative_to(RAW)
    folder = rel.parts[0] if len(rel.parts) > 1 else "(루트)"

    folder_count[folder] += 1
    folder_size[folder] += len(text)
    sizes.append((len(text), str(rel)))

    hangul = len(re.findall(r"[가-힣]", text))
    letters = len(re.findall(r"[가-힣A-Za-z]", text))
    ratio = hangul / letters if letters else 0
    if ratio < 0.1:
        low_korean.append((round(ratio, 2), str(rel)))

    if "docs_src" in text:
        docs_src_files += 1

print("[폴더별 파일 수 / 글자 수]")
for folder in sorted(folder_count):
    print(f"  {folder:<12} {folder_count[folder]:>4}개  {folder_size[folder]:>8}자")

print(f"\n[한국어 비율 10% 미만 파일] {len(low_korean)}개")
for ratio, name in sorted(low_korean)[:15]:
    print(f"  {ratio}  {name}")

print(f"\n[docs_src 참조가 있는 파일] {docs_src_files}개")

print("\n[가장 긴 파일 5개]")
for size, name in sorted(sizes, reverse=True)[:5]:
    print(f"  {size:>6}자  {name}")
