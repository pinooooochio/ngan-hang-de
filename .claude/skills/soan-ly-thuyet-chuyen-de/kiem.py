"""Kiểm tra file lý thuyết: tách khối như trang Import, rồi biên dịch thử bằng XeLaTeX với nhd.sty.
Dùng: python kiem.py file1.tex [file2.tex ...] [--khong-pdf]"""
import shutil, sys, tempfile
from pathlib import Path
import nganhangde
from nganhangde import compile as C, theory
args = [x for x in sys.argv[1:] if not x.startswith("--")]
nopdf = "--khong-pdf" in sys.argv
tpl = Path(nganhangde.__file__).parent / "templates"
bad = 0
for f in args:
    src = Path(f).read_text(encoding="utf-8")
    p = theory.parse(src)
    print(f"== {f}")
    for ln, m in p.errors: print(f"  LỖI dòng {ln}: {m}"); bad += 1
    for ln, m in p.warnings: print(f"  cảnh báo dòng {ln}: {m}")
    for sec in p.sections:
        kinds = {}
        for b in sec.blocks: kinds[b.kind] = kinds.get(b.kind, 0) + 1
        dangs = sorted({b.dang or "(chung)" for b in sec.blocks})
        print(f"  {sec.topic['path']}: {len(sec.blocks)} khối {kinds}")
        print(f"    phần: {dangs}")
        miss = [d for d in sec.topic["dang"] if d not in dangs]
        if miss: print(f"    dạng chưa có khối: {miss}")
    if p.errors or nopdf or not C.latex_available():
        continue
    with tempfile.TemporaryDirectory() as d:
        for sty in ("nhd.sty", "nhd-hinh.sty"): shutil.copy(tpl / sty, d)
        tex = Path(d) / "thu.tex"
        tex.write_text("\\documentclass[12pt]{article}\n\\usepackage{nhd}\n\\begin{document}\n" + src +
                       "\n\\end{document}\n", encoding="utf-8")
        r = C.compile_tex(tex)
        if r.ok: print("  PDF: biên dịch được")
        else:
            bad += 1
            log = tex.with_suffix(".log")
            msg, line = C.first_error(log.read_text(errors="replace")) if log.exists() else (r.error, None)
            print(f"  LỖI biên dịch: {msg or r.error}" + (f" (dòng {line - 3} của file)" if line else ""))
print("TỔNG LỖI:", bad)
sys.exit(1 if bad else 0)
