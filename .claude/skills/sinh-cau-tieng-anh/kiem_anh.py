"""Kiểm thêm cho câu tiếng Anh (sau `nhd import --thu`): nháy kép thẳng, lời giải nhắc chữ cái phương án,
cỡ cụm đoạn văn và số chỗ trống, vị trí đáp án đúng, câu trùng nhau giữa các file của đợt.
Dùng: python kiem_anh.py file1.tex [file2.tex ...]"""
import re, sys
from collections import Counter
from pathlib import Path
from nganhangde import parser
from nganhangde.models import QuestionType

LETTER = re.compile(r"(?i:chọn|đáp án|phương án)\s+\(?[ABCD]\)?(?![a-zA-Z])")
bad, pos, seen = 0, Counter(), {}
for f in sys.argv[1:]:
    qs = parser.parse_text(Path(f).read_text(encoding="utf-8"))
    print(f"== {f}: {len(qs)} câu")
    groups = {}
    for q in qs:
        where = f"dòng {q.line}"
        texts = [q.stem, q.solution, *(c.content for c in q.choices)]
        if any('"' in t for t in texts):
            print(f"  LỖI {where}: có dấu nháy kép thẳng \", phải viết “...”"); bad += 1
        if LETTER.search(q.solution):
            print(f"  LỖI {where}: lời giải nhắc chữ cái phương án ({LETTER.search(q.solution).group(0)})"); bad += 1
        if q.type == QuestionType.MCQ and q.choices and not parser.fixed_order(q.choices):
            if len(q.choices) != 4:
                print(f"  LỖI {where}: mcq có {len(q.choices)} phương án (chỉ TFNG / YNNG được 3)"); bad += 1
            for i, c in enumerate(q.choices):
                if c.is_correct: pos["ABCD"[i] if i < 4 else "?"] += 1
        key = parser.normalize(q.stem) + "|" + "|".join(sorted(parser.normalize(c.content) for c in q.choices))
        if q.stem.strip() and key in seen:
            print(f"  LỖI {where}: trùng câu ở {seen[key]}"); bad += 1
        seen.setdefault(key, f"{f} {where}")
        if q.passage is not None:
            groups.setdefault(q.passage.line, q.passage)
    for ln, pp in groups.items():
        blanks = pp.blanks()
        if not 3 <= pp.size <= 10:
            print(f"  cảnh báo đoạn văn dòng {ln}: {pp.size} câu (nên 5–8)")
        if blanks and blanks != list(range(1, pp.size + 1)):
            print(f"  LỖI đoạn văn dòng {ln}: chỗ trống {blanks} không khớp {pp.size} câu (phải \\cho{{1}}..\\cho{{{pp.size}}})"); bad += 1
        words = len(re.sub(r"\\[a-zA-Z]+(\{[^}]*\})?", " ", pp.content).split())
        print(f"  đoạn văn dòng {ln}: {pp.size} câu, khoảng {words} từ")
total = sum(pos.values())
if total:
    print("Vị trí đáp án đúng (mcq 4 phương án):", dict(sorted(pos.items())),
          "- lệch" if max(pos.values()) > 0.4 * total and total >= 8 else "- ổn")
print("TỔNG LỖI:", bad)
sys.exit(1 if bad else 0)
