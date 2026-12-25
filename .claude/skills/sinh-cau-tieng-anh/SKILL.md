---
name: "sinh-cau-tieng-anh"
description: "Dùng khi pinocchio muốn sinh hàng loạt câu trắc nghiệm Tiếng Anh (THPT, IELTS, đại học, chuyên ngành; cả câu theo đoạn văn) cho ngân hàng đề bằng 3 subagent rồi import dạng nháp."
---

# Sinh câu trắc nghiệm Tiếng Anh hàng loạt bằng 3 subagent

Bản Tiếng Anh của skill sinh-cau-hang-loat. Phiên chính (main) chốt mục tiêu, lấy prompt, kiểm tra và import. Ba subagent (Tí, Sửu, Dần) chỉ viết file .tex. Không mở PR, không sửa code của app. Câu luôn vào dạng NHÁP.

Quy ước của môn: đề bài, phương án, đoạn văn bằng TIẾNG ANH; lời giải `\loigiai` bằng TIẾNG VIỆT (giải thích vì sao đúng và vì sao các phương án khác sai). Không có câu tham số, `@kiemtra`, hình TikZ.

## 0. Gọi `nhd` và script qua Docker

App chạy bằng `docker compose up -d` trong thư mục repo `ngan-hang-de`. DB không mở cổng, nên MỌI lệnh chạy trong container `app`, từ thư mục chứa docker-compose.yml:

```bash
docker compose ps                                   # app phải đang chạy; nếu không, báo người dùng chạy docker compose up -d
docker compose exec -T app nhd tags                 # cây thẻ, số câu
```

- `./out` trên máy là `/app/out` trong container. File của đợt để ở `out/sinh/<đợt>/`.
- Ghi ra file thì chuyển hướng phía máy: `docker compose exec -T app nhd prompt ... > out/sinh/<đợt>/prompt/<lô>.txt`.
- Đọc file thì dùng đường dẫn trong container: `/app/out/sinh/<đợt>/ti/<lô>.tex`.
- Script kiểm thêm `kiem_anh.py`: trong repo nằm cạnh SKILL.md, chép một lần `mkdir -p out/sinh/_cong-cu && cp .claude/skills/sinh-cau-tieng-anh/kiem_anh.py out/sinh/_cong-cu/`; không có thì chép từ mục Script cuối skill. Chạy: `docker compose exec -T app python /app/out/sinh/_cong-cu/kiem_anh.py <file trong container> ...`
- Phiên Claude Code trên web (không chạm DB của người dùng): clone repo, `pip install -e .`, `NHD_DB=sqlite:////tmp/en.db`, chạy `nhd` và script bằng python thường; DB trống nên không đếm được câu sẵn có, hỏi người dùng. File kết quả để ở `/mnt/project-files/sinh/<đợt>/`.

## 1. Chốt mục tiêu

Người dùng đưa: lớp / bậc (Tiếng Anh 10, 11, 12, IELTS, Tiếng Anh đại học, Tiếng Anh chuyên ngành), phần, chủ đề, dạng câu, số câu, tỉ lệ mức độ (mặc định NB 30%, TH 30%, VD 30%, VDC 10%), loại câu (mặc định mcq).

1. Khung ở `src/nganhangde/templates/chuong-trinh-anh.toml`: thẻ là `<Lớp> / <Phần> / <Chủ đề> / <Dạng câu>`, ví dụ `Tiếng Anh 12 / Ngữ pháp / Đảo ngữ / Tìm lỗi sai`, `IELTS / Reading / Đọc hiểu thông tin / True / False / Not Given`. Phần THPT: Ngữ âm, Ngữ pháp, Từ vựng, Giao tiếp, Đọc hiểu, Viết. Tên chủ đề và dạng phải chép ĐÚNG khung; người dùng gọi khác thì gắn vào tên gần nhất và đưa ý đó vào `--ghi-chu`. Không tự đặt dạng mới.
2. Đếm câu đã có: `nhd list --the tieng-anh-12/ngu-phap/dao-ngu --muc TH` (đường dẫn slug, không dấu). Chỉ sinh phần còn thiếu, trừ khi người dùng muốn sinh thêm hẳn.
3. Chia ô: mỗi ô = (lớp, chủ đề, dạng, mức độ, loại, số câu); tách thành lô tối đa 30 câu (giới hạn của `nhd prompt`).
4. **Chủ đề theo đoạn văn** (Đọc hiểu: Điền từ vào đoạn văn, Điền câu vào đoạn văn, Đọc hiểu đoạn văn; IELTS Reading; Sắp xếp câu nếu viết thành cụm): câu đi theo CỤM `\begin{doanvan}`, mỗi cụm cùng một mức độ. Ghép đề lấy các chủ đề này theo SỐ ĐOẠN, nên chốt mục tiêu bằng số đoạn rồi quy ra câu: điền từ 5–6 câu/đoạn, đọc hiểu 8 câu/đoạn, IELTS 6–8. `--so` của lô = số đoạn × số câu/đoạn (ví dụ 3 đoạn điền từ → `--so 18`) và ghi cỡ cụm vào `--ghi-chu` ("3 đoạn, mỗi đoạn 6 câu").
5. TRUE / FALSE / NOT GIVEN và YES / NO / NOT GIVEN là mcq 3 phương án đúng thứ tự (app giữ nguyên thứ tự khi ra đề).
6. Tổng hơn 300 câu thì cho người dùng xem bảng ô một lần rồi làm.

## 2. Lấy đúng prompt của app cho từng lô

```bash
docker compose exec -T app nhd prompt --lop "Tiếng Anh 12" --chu-de "Đảo ngữ" --dang "Tìm lỗi sai" --muc TH --loai mcq --so 30 > out/sinh/<đợt>/prompt/<mã-lô>.txt
```

`--chu-de` chỉ là tên chủ đề (app tự thêm tầng Phần). Lớp là môn Tiếng Anh nên app tự dùng prompt Tiếng Anh: định dạng ex_test (`\choice`, `\True`, `\loigiai`), cách viết cụm `doanvan` với `\cho{k}`, quy tắc phương án nhiễu, câu mẫu đã duyệt và các câu đã có trong chủ đề để tránh trùng. Bỏ `--dang` thì prompt tự phân bổ đều các dạng của chủ đề.

## 3. Chia cho 3 subagent

- Chia lô cho số câu gần bằng nhau; mỗi người giữ trọn một số chủ đề / dạng (hai người không cùng viết một chủ đề đoạn văn, dễ trùng ngữ cảnh).
- Gọi 3 `Agent` trong cùng một lượt. Đề bài mỗi người:

```text
Mục tiêu: sinh câu Tiếng Anh theo các file prompt sau, mỗi prompt ra một file .tex
File prompt: out/sinh/<đợt>/prompt/<mã-lô>.txt, ...
Ghi kết quả vào: out/sinh/<đợt>/<tên-lính>/<mã-lô>.tex (chỉ ghi trong thư mục này, UTF-8)
Yêu cầu: đúng số câu, đúng định dạng và dòng % @tags trong prompt; đề bằng tiếng Anh chuẩn, tự nhiên, đúng trình độ;
  lời giải tiếng Việt nêu quy tắc / nghĩa và lí do loại từng phương án nhiễu, không nhắc chữ cái A/B/C/D;
  tự làm lại từng câu và chắc chắn chỉ ĐÚNG MỘT đáp án chấp nhận được (câu nào còn hai đáp án hợp lý thì sửa hoặc bỏ);
  phương án nhiễu cùng từ loại, độ dài tương đương; đáp án đúng rải đều A–D;
  dấu nháy kép viết “...”, không dùng " thẳng; kí tự \%, \&, \$, \# viết có dấu \;
  câu theo đoạn văn: mỗi \cho{k} ứng với câu thứ k của cụm, đánh số từ 1 trong từng cụm; đoạn văn 150–300 từ, mỗi đoạn một ngữ cảnh khác nhau
Kiểm tra từng file, sửa đến khi cả hai báo 0 lỗi:
  docker compose exec -T app nhd import --thu /app/out/sinh/<đợt>/<tên-lính>/<mã-lô>.tex
  docker compose exec -T app python /app/out/sinh/_cong-cu/kiem_anh.py /app/out/sinh/<đợt>/<tên-lính>/<mã-lô>.tex
Báo cáo: mỗi file bao nhiêu câu / bao nhiêu đoạn văn, cảnh báo còn lại
```

## 4. Main kiểm tra và import

1. Chạy `nhd import --thu` và `kiem_anh.py` trên MỌI file của đợt trong một lệnh (`kiem_anh.py` dò cả câu trùng giữa các file): 0 lỗi, vị trí đáp án không lệch. Cộng số câu / số đoạn theo ô, so với mục tiêu; ô thiếu giao bù cho lính rảnh. Lệch đáp án nhiều thì dùng skill rebalance-mcq-answers hoặc bảo lính đổi chỗ phương án.
2. Tự đọc lướt khoảng 1 câu trên 10 (ưu tiên VD/VDC, tìm lỗi sai, đọc hiểu suy luận): đáp án có thật sự duy nhất, tiếng Anh có tự nhiên không. Sai thì sửa hoặc giao lại.
3. Import nháp: `docker compose exec -T app nhd import --nhap /app/out/sinh/<đợt>/<tên-lính>/<mã-lô>.tex` (câu trùng tự bỏ qua; mỗi cụm đoạn văn được mã D-xxxxxx). Phiên web: gộp file vào `/mnt/project-files/sinh/<đợt>/tat-ca.tex` để người dùng tải lên trang Import, chọn nháp.
4. Báo người dùng: bảng ô (mục tiêu / đã thêm / trùng / lỗi, số đoạn với chủ đề đoạn văn), nhắc duyệt câu nháp ở http://localhost:8000 (bật môn Tiếng Anh trên thanh đầu) trước khi ra đề.

## Lưu ý

- Không bao giờ import thẳng trạng thái đã duyệt.
- Câu trong đoạn văn không sinh được biến thể; muốn nhiều đề khác nhau thì sinh thêm đoạn.
- Ngữ âm (phát âm, trọng âm): gạch chân đúng phần chữ được hỏi (w\underline{ea}ther); kiểm phiên âm theo từ điển chuẩn, không chắc thì bỏ câu.
- Writing / Speaking IELTS là essay (bài mẫu tiếng Anh + ghi chú chấm tiếng Việt), không phải mcq.

## Script (chép vào out/sinh/_cong-cu/kiem_anh.py)

```python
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
```
