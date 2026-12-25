"""Thêm lý thuyết vào app ở dạng NHÁP (thêm vào sau, khối trùng hệt bị bỏ qua), như trang /ly-thuyet/import.
Dùng: python nhap.py --nguon "<tên đợt>" file1.tex [file2.tex ...]"""
import argparse
from pathlib import Path
from nganhangde import theory
from nganhangde.db import make_session
a = argparse.ArgumentParser(); a.add_argument("--nguon", required=True); a.add_argument("files", nargs="+")
o = a.parse_args()
s = make_session()
for f in o.files:
    p = theory.parse(Path(f).read_text(encoding="utf-8"))
    if p.errors:
        print(f"BỎ QUA {f}: dòng {p.errors[0][0]}: {p.errors[0][1]}"); continue
    for sec in p.sections:
        old = {(b.kind, b.title or "", b.content, b.dang or "", b.ref_code or "")
               for b in theory.topic_blocks(s, sec.topic["path"])}
        new = [b for b in sec.blocks if b.key() not in old]
        r = theory.save_topic(s, sec.topic, new, username="claude", source=o.nguon, append=True, action="import")
        s.commit()
        print(f"{f} -> {sec.topic['path']}: thêm {r['added']} khối nháp, bỏ {len(sec.blocks) - len(new)} khối trùng")
