"""Xem chủ đề trong khung + phần còn thiếu lý thuyết. Dùng: python xem.py "Lớp 12 / Tên chủ đề" ..."""
import sys
from nganhangde import theory, theorygen
from nganhangde.db import make_session
s = make_session()
for spec in sys.argv[1:]:
    t = theory.find_topic(spec)
    if t is None:
        print("KHÔNG CÓ trong khung:", spec); continue
    m = theorygen.missing_parts(s, t)
    print(t["path"], "|", " / ".join(t["names"]), "| đã có", len(theory.topic_blocks(s, t["path"])), "khối")
    print("  dạng:", t["dang"])
    print("  kiến thức chung:", "THIẾU" if m["general"] else "đã có", "| dạng chưa có:", m["dang"])
