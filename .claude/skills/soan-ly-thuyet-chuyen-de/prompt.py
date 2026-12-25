"""In prompt soạn lý thuyết của app (SYSTEM + yêu cầu) cho một chủ đề.
Dùng: python prompt.py "<chủ đề>" [--vidu 2] [--chi-thieu] [--dang "A|B"] [--khong-chung] [--ghi-chu "..."]"""
import argparse
from nganhangde import theory, theorygen
from nganhangde.db import make_session
a = argparse.ArgumentParser()
a.add_argument("chude"); a.add_argument("--vidu", type=int, default=2)
a.add_argument("--chi-thieu", action="store_true"); a.add_argument("--dang", default="")
a.add_argument("--khong-chung", action="store_true"); a.add_argument("--ghi-chu", default="")
o = a.parse_args()
s = make_session()
t = theory.find_topic(o.chude)
if t is None:
    raise SystemExit(f"KHÔNG CÓ trong khung: {o.chude}")
dang = [d for d in o.dang.split("|") if d.strip()] or list(t["dang"])
general = not o.khong_chung
if o.chi_thieu:
    m = theorygen.missing_parts(s, t)
    dang = [d for d in dang if d in m["dang"]]
    general = general and m["general"]
p = theorygen.normalize({"path": t["path"], "general": general, "dang": dang, "examples": o.vidu, "note": o.ghi_chu})
system, user = theorygen.build_prompt(s, p)
print(system); print(); print("=" * 60); print(user); print()
print(f"Dòng đầu tiên của file kết quả phải là: % @chude: {' / '.join(t['names'])}")
