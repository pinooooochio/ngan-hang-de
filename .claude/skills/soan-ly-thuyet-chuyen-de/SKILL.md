---
name: "soan-ly-thuyet-chuyen-de"
description: "Dùng khi pinocchio muốn soạn phần lý thuyết cho một hay nhiều chủ đề (định nghĩa, công thức, phương pháp, ví dụ có lời giải theo dạng bài) để đưa vào module Lý thuyết và xuất chuyên đề PDF, chia việc cho 3 subagent."
---

# Soạn lý thuyết chuyên đề bằng 3 subagent

Phiên chính (main) chốt mục tiêu, lấy prompt, kiểm tra và đưa vào app. Ba subagent (Tí, Sửu, Dần) chỉ viết file .tex lý thuyết. Không mở PR, không sửa code của app. Lý thuyết luôn vào dạng NHÁP; người dùng duyệt trên web rồi mới tạo chuyên đề.

## 0. Hai cách chạy

`nhd` chưa có lệnh cho lý thuyết, nên skill dùng 4 script Python nhỏ gọi thẳng lõi của app (`nganhangde.theory`, `nganhangde.theorygen`). Main chép 4 script vào thư mục `out/lythuyet/_cong-cu/` (nếu chưa có), giữ nguyên nội dung. Trong repo, 4 script nằm sẵn cạnh SKILL.md: `mkdir -p out/lythuyet/_cong-cu && cp .claude/skills/soan-ly-thuyet-chuyen-de/*.py out/lythuyet/_cong-cu/`; không có thì chép từ mục Script ở cuối skill.

**A. Claude Code trên máy Windows (app chạy bằng Docker).** Chạy từ thư mục repo `ngan-hang-de` (chứa docker-compose.yml). DB không mở cổng, nên mọi script chạy trong container `app`:

```bash
docker compose ps                     # app phải đang chạy, nếu không báo người dùng chạy docker compose up -d
docker compose exec -T app python /app/out/lythuyet/_cong-cu/xem.py "Lớp 12 / Nguyên hàm và tích phân"
```

- `./out` trên máy là `/app/out` trong container. File của đợt để ở `out/lythuyet/<đợt>/`.
- Lệnh ghi ra file thì chuyển hướng phía máy: `docker compose exec -T app python /app/out/lythuyet/_cong-cu/prompt.py "..." > out/lythuyet/<đợt>/prompt/<mã>.txt`
- Lệnh đọc file thì đưa đường dẫn trong container: `/app/out/lythuyet/<đợt>/ti/<mã>.tex`.
- Container đã có XeLaTeX nên `kiem.py` biên dịch thử được.

**B. Phiên Claude Code trên web (không chạm được DB của người dùng).** Clone repo `pinooooochio/ngan-hang-de`, `pip install -e .`, đặt `NHD_DB=sqlite:////tmp/lt.db` rồi chạy script bằng `python3` thường. DB này trống, nên `xem.py` / `--chi-thieu` coi như chưa có lý thuyết nào: hỏi người dùng chủ đề nào đã có lý thuyết, hoặc soạn đủ. Muốn `kiem.py` biên dịch thử thì cài `apt-get install -y texlive-xetex texlive-latex-extra` (thiếu TeX thì script chỉ tách khối, bỏ qua bước PDF). File kết quả để ở `/mnt/project-files/lythuyet/<đợt>/`; người dùng tự import trên web (mục 4).

## 1. Chốt mục tiêu

Người dùng đưa: danh sách chủ đề (có thể kèm dạng), số ví dụ mỗi dạng (mặc định 2, tối đa 4), yêu cầu thêm (ví dụ "nhấn mạnh đổi biến", "ví dụ mức VD"). Không nói thì soạn đủ kiến thức chung + mọi dạng của chủ đề, mỗi dạng: phương pháp giải, 2 ví dụ có lời giải từ dễ đến khó, lưu ý nếu có.

1. Chạy `xem.py "<Lớp / Chủ đề>" ...` cho mọi chủ đề. Script in đường dẫn chuẩn, tên các dạng trong khung chương trình và phần còn thiếu. Chủ đề "KHÔNG CÓ trong khung" thì tìm tên gần nhất trong `src/nganhangde/templates/chuong-trinh.toml` (Toán) hoặc `chuong-trinh-anh.toml` (Tiếng Anh); đại học có tầng Học phần / Chương / Chủ đề.
2. Tên dạng người dùng gọi khác khung (ví dụ "Tích phân đổi biến") thì gắn vào dạng có sẵn gần nhất ("Tích phân") và đưa ý đó vào `--ghi-chu`. Tuyệt đối không tự đặt tên dạng mới: `% @dang` sai tên là lỗi import.
3. Mặc định chỉ soạn phần còn thiếu (`--chi-thieu`), trừ khi người dùng muốn soạn lại.
4. Nếu hơn 10 chủ đề, cho người dùng xem bảng (chủ đề, phần soạn, số ví dụ) một lần rồi làm.

## 2. Lấy đúng prompt của app

Mỗi chủ đề là một lô (chủ đề quá nhiều dạng, trên 6, thì tách thành 2 lô bằng `--dang "A|B|C"`, lô thứ hai thêm `--khong-chung`):

```bash
python prompt.py "Lớp 12 / Nguyên hàm và tích phân" --vidu 2 --chi-thieu --ghi-chu "..." > out/lythuyet/<đợt>/prompt/<mã-lô>.txt
```

Prompt in ra gồm phần SYSTEM (định dạng khối bắt buộc: `dinhnghia`, `dinhly`, `congthuc`, `phuongphap`, `vidu` + `loigiai`, `luuy`; Tiếng Anh dùng `cautruc`, `cachdung`, `tuvung`, ...), đề cương của chủ đề, danh sách dạng phải chép đúng, các khối đã có (không viết lại), và dòng `% @chude:` mà file kết quả phải mở đầu. Đây cũng chính là prompt nút "Claude soạn…" trên web dùng.

## 3. Chia cho 3 subagent

- Chia lô sao cho khối lượng gần bằng nhau (tính theo số dạng × số ví dụ); mỗi chủ đề chỉ một người viết, tránh trùng ý.
- Gọi 3 `Agent` trong cùng một lượt để chạy song song. Đề bài mỗi người ghi đủ:

```text
Mục tiêu: soạn lý thuyết theo các file prompt sau, mỗi prompt ra một file .tex
File prompt: out/lythuyet/<đợt>/prompt/<mã-lô>.txt, ...
Ghi kết quả vào: out/lythuyet/<đợt>/<tên-lính>/<mã-lô>.tex (chỉ ghi trong thư mục này, UTF-8)
Dòng đầu mỗi file: đúng dòng "% @chude: ..." ở cuối prompt. Tên dạng sau "% @dang:" chép nguyên văn từ prompt.
Yêu cầu: làm đúng phần SYSTEM của prompt; chỉ các môi trường được phép, không \documentclass, \section, gói lạ, lệnh tự định nghĩa;
  định nghĩa / định lý đúng sách giáo khoa CT 2018 (hoặc đề cương học phần); ví dụ có số liệu cụ thể, lời giải từng bước,
  tự tính lại đáp số (đáp số nào không chắc thì đổi ví dụ, không đoán); TikZ chỉ khi thật cần.
Kiểm tra: chạy kiem.py cho từng file (lệnh ở mục 0), sửa đến khi "TỔNG LỖI: 0"
Báo cáo: mỗi file bao nhiêu khối theo loại, dạng nào chưa có khối, cảnh báo còn lại
```

## 4. Main kiểm tra và đưa vào app

1. Chạy `kiem.py` trên mọi file: 0 lỗi tách khối, 0 lỗi biên dịch, mọi dạng được giao đều có khối. Dạng thiếu thì giao bù.
2. Tự đọc lướt các ví dụ VD và công thức quan trọng; sai thì sửa hoặc giao lại.
3. Đưa vào app ở dạng nháp:
   - Cách A: `docker compose exec -T app python /app/out/lythuyet/_cong-cu/nhap.py --nguon "Claude <đợt>" /app/out/lythuyet/<đợt>/ti/*.tex ...` (thêm vào sau lý thuyết sẵn có, khối trùng hệt tự bỏ qua). Lưu ý: đường dẫn có `*` phải để shell trong container mở, nên dùng `sh -c '...'` hoặc liệt kê từng file.
   - Cách B: gộp các file vào `/mnt/project-files/lythuyet/<đợt>/tat-ca.tex` (mỗi chủ đề vẫn mở đầu bằng dòng `% @chude:` riêng, một file import được nhiều chủ đề). Người dùng mở http://localhost:8000/ly-thuyet/import, dán hoặc tải file, chọn "Thêm vào sau lý thuyết", để nháp.
4. Báo người dùng: bảng chủ đề (số khối theo loại, dạng đã phủ, lỗi), nhắc duyệt ở trang Lý thuyết của từng chủ đề (/ly-thuyet), rồi tạo chuyên đề ở /chuyen-de (lý thuyết + bài tập theo dạng / mức độ, đáp án cuối quyển). Bài tập trong chuyên đề lấy từ câu ĐÃ DUYỆT của ngân hàng: dạng nào ít câu thì gợi ý chạy skill sinh-cau-hang-loat cho dạng đó.

## Lưu ý

- Không bao giờ duyệt thẳng lý thuyết; không dùng "Thay cả lý thuyết" khi chủ đề đã có khối, trừ khi người dùng bảo.
- Muốn lấy câu có sẵn làm ví dụ thì viết `\cauhoi{Q01234}` (mã câu thật, kiểm bằng `nhd show Q01234`); không bịa mã.
- Các khối đứng trước dòng `% @dang` đầu tiên là kiến thức chung của chủ đề.

## Script (chép vào out/lythuyet/_cong-cu/)

### xem.py

```python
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
```

### prompt.py

```python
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
```

### kiem.py

```python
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
```

### nhap.py

```python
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
```