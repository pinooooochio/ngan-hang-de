---
name: "soan-ly-thuyet-tieng-anh"
description: "Dùng khi pinocchio muốn soạn lý thuyết Tiếng Anh theo chủ đề (cấu trúc, cách dùng, từ vựng, cách làm từng dạng câu, ví dụ có giải thích) cho module Lý thuyết và chuyên đề PDF, chia việc cho 3 subagent."
---

# Soạn lý thuyết Tiếng Anh bằng 3 subagent

Bản Tiếng Anh của skill soan-ly-thuyet-chuyen-de. Phiên chính (main) chốt mục tiêu, lấy prompt, kiểm tra và đưa vào app. Ba subagent (Tí, Sửu, Dần) chỉ viết file .tex lý thuyết. Không mở PR, không sửa code của app. Lý thuyết luôn vào dạng NHÁP; người dùng duyệt trên web rồi mới tạo chuyên đề.

Quy ước của môn: phần giải thích bằng TIẾNG VIỆT; cấu trúc, câu ví dụ, từ vựng bằng tiếng Anh kèm nghĩa / bản dịch tiếng Việt. Không công thức toán, không hình.

## 0. Công cụ và cách chạy

Dùng chung 4 script của skill soan-ly-thuyet-chuyen-de (`xem.py`, `prompt.py`, `kiem.py`, `nhap.py`); chúng tự nhận môn Tiếng Anh từ chủ đề. Chép một lần vào `out/lythuyet/_cong-cu/` nếu chưa có: `mkdir -p out/lythuyet/_cong-cu && cp .claude/skills/soan-ly-thuyet-chuyen-de/*.py out/lythuyet/_cong-cu/` (ngoài repo thì chép từ mục Script của skill soan-ly-thuyet-chuyen-de).

**A. Claude Code trên máy (app chạy bằng Docker).** Từ thư mục repo `ngan-hang-de`:

```bash
docker compose ps                     # app phải đang chạy, nếu không báo người dùng chạy docker compose up -d
docker compose exec -T app python /app/out/lythuyet/_cong-cu/xem.py "Tiếng Anh 12 / Đảo ngữ" "IELTS / Nối thông tin"
```

- `./out` trên máy là `/app/out` trong container. File của đợt để ở `out/lythuyet/<đợt>/`.
- Ghi ra file thì chuyển hướng phía máy: `docker compose exec -T app python /app/out/lythuyet/_cong-cu/prompt.py "..." > out/lythuyet/<đợt>/prompt/<mã>.txt`
- Đọc file thì dùng đường dẫn trong container: `/app/out/lythuyet/<đợt>/ti/<mã>.tex`. Container có XeLaTeX nên `kiem.py` biên dịch thử được.

**B. Phiên Claude Code trên web.** Clone repo, `pip install -e .`, `NHD_DB=sqlite:////tmp/lt.db`, chạy script bằng `python3`. DB trống nên coi như chưa có lý thuyết nào: hỏi người dùng chủ đề nào đã có, hoặc soạn đủ. Không có XeLaTeX thì `kiem.py` chỉ tách khối. File kết quả để ở `/mnt/project-files/lythuyet/<đợt>/`.

## 1. Chốt mục tiêu

Người dùng đưa: danh sách chủ đề (có thể kèm dạng câu), số ví dụ mỗi dạng (mặc định 2, tối đa 4), yêu cầu thêm. Không nói thì soạn đủ kiến thức chung + mọi dạng câu của chủ đề.

1. Khung ở `src/nganhangde/templates/chuong-trinh-anh.toml`: `<Lớp> / <Phần> / <Chủ đề>`, lớp là Tiếng Anh 10/11/12 (phần Ngữ âm, Ngữ pháp, Từ vựng, Giao tiếp, Đọc hiểu, Viết), IELTS (Reading, Writing, Speaking, Từ vựng và ngữ pháp), Tiếng Anh đại học, Tiếng Anh chuyên ngành. `xem.py` nhận cả `"Tiếng Anh 12 / Đảo ngữ"` (bỏ tầng Phần), in đường dẫn chuẩn, tên các dạng và phần còn thiếu. "KHÔNG CÓ trong khung" thì tìm tên gần nhất trong file toml.
2. Ở môn Anh, "dạng" là DẠNG CÂU HỎI (Chọn đáp án đúng, Tìm lỗi sai, Viết lại câu, Thông báo quảng cáo, Matching headings, Writing Task 2 Opinion...). Tên dạng chép đúng khung; người dùng gọi khác thì gắn vào dạng gần nhất, ý đó đưa vào `--ghi-chu`. `% @dang` sai tên là lỗi import.
3. Mặc định chỉ soạn phần còn thiếu (`--chi-thieu`).
4. Hơn 10 chủ đề thì cho người dùng xem bảng (chủ đề, phần soạn, số ví dụ) một lần rồi làm.

## 2. Nội dung cần có theo loại chủ đề

Prompt của app đã quy định định dạng; đây là khung nội dung main ghi vào `--ghi-chu` khi người dùng không nói gì thêm:

- **Ngữ pháp** (thì, bị động, mệnh đề quan hệ, đảo ngữ...): kiến thức chung gồm `dinhnghia`, các `cautruc` (khẳng định / phủ định / nghi vấn hoặc từng biến thể), `cachdung` mỗi ý một `\item` có câu ví dụ + dịch, dấu hiệu nhận biết, `luuy` lỗi hay gặp của học sinh Việt Nam. Mỗi dạng câu: `phuongphap` cách nhận ra đáp án / lỗi / cách viết lại, rồi `vidu`.
- **Từ vựng** (chủ điểm, cấu tạo từ, collocation, phrasal verb, idiom): `tuvung` dạng bảng hoặc danh sách: từ (từ loại) /phiên âm IPA/: nghĩa, ví dụ; cấu tạo từ thì thêm bảng tiền tố / hậu tố theo từ loại.
- **Ngữ âm**: quy tắc phát âm / trọng âm theo nhóm, bảng ví dụ có phiên âm IPA, ngoại lệ thường gặp trong đề.
- **Giao tiếp**: tình huống, mẫu câu mời / đề nghị / khen / xin lỗi và cách đáp phù hợp.
- **Đọc hiểu, điền từ, IELTS Reading**: kỹ năng (skimming, scanning, paraphrase, từ quy chiếu, suy luận) trong `phuongphap`; ví dụ là một đoạn ngắn 80–150 từ kèm 1–2 câu hỏi, lời giải chỉ ra câu căn cứ trong đoạn.
- **Writing / Speaking IELTS**: cấu trúc bài, dàn ý, cụm từ dùng được (`tuvung`), tiêu chí chấm; ví dụ là đề + bài mẫu ngắn + nhận xét tiếng Việt.

## 3. Lấy prompt và chia cho 3 subagent

Mỗi chủ đề là một lô (trên 6 dạng thì tách 2 lô bằng `--dang "A|B|C"`, lô sau thêm `--khong-chung`):

```bash
python prompt.py "Tiếng Anh 12 / Ngữ pháp / Đảo ngữ" --vidu 2 --chi-thieu --ghi-chu "..." > out/lythuyet/<đợt>/prompt/<mã-lô>.txt
```

Prompt dùng SYSTEM Tiếng Anh của app (khối `cautruc`, `cachdung`, `tuvung`, `dinhnghia`, `phuongphap`, `vidu` + `loigiai`, `luuy`), chính là prompt nút "Claude soạn…" trên web. Chia lô cho khối lượng gần bằng nhau, mỗi chủ đề một người; gọi 3 `Agent` trong cùng một lượt:

```text
Mục tiêu: soạn lý thuyết Tiếng Anh theo các file prompt sau, mỗi prompt ra một file .tex
File prompt: out/lythuyet/<đợt>/prompt/<mã-lô>.txt, ...
Ghi kết quả vào: out/lythuyet/<đợt>/<tên-lính>/<mã-lô>.tex (chỉ ghi trong thư mục này, UTF-8)
Dòng đầu mỗi file: đúng dòng "% @chude: ..." ở cuối prompt. Tên dạng sau "% @dang:" chép nguyên văn từ prompt.
Yêu cầu: làm đúng phần SYSTEM; chỉ các môi trường được phép, không \documentclass, \section, gói lạ, lệnh tự định nghĩa;
  giải thích tiếng Việt, ví dụ tiếng Anh chuẩn, tự nhiên, mỗi câu ví dụ có dịch; cấu trúc đúng ngữ pháp chuẩn
  (Anh–Anh hoặc Anh–Mỹ nhất quán); phiên âm IPA đúng từ điển (không chắc thì bỏ phiên âm, không đoán);
  ví dụ có đáp án duy nhất, lời giải nêu căn cứ; dấu nháy kép viết “...”, không " thẳng; kí tự \%, \&, \$, \# có dấu \
Kiểm tra: chạy kiem.py cho từng file (lệnh ở mục 0), sửa đến khi "TỔNG LỖI: 0"
Báo cáo: mỗi file bao nhiêu khối theo loại, dạng nào chưa có khối, cảnh báo còn lại
```

## 4. Main kiểm tra và đưa vào app

1. Chạy `kiem.py` trên mọi file: 0 lỗi tách khối, 0 lỗi biên dịch, mọi dạng được giao đều có khối. Dạng thiếu thì giao bù. Dò thêm nháy kép thẳng: `grep -n '"' out/lythuyet/<đợt>/*/*.tex` phải rỗng.
2. Tự đọc lướt cấu trúc và ví dụ quan trọng (đảo ngữ, câu điều kiện, phiên âm, trọng âm hay có ngoại lệ); sai thì sửa hoặc giao lại.
3. Đưa vào app ở dạng nháp:
   - Cách A: `docker compose exec -T app sh -c 'python /app/out/lythuyet/_cong-cu/nhap.py --nguon "Claude <đợt>" /app/out/lythuyet/<đợt>/*/*.tex'` (thêm vào sau lý thuyết sẵn có, khối trùng hệt tự bỏ qua).
   - Cách B: gộp các file vào `/mnt/project-files/lythuyet/<đợt>/tat-ca.tex` (mỗi chủ đề vẫn mở đầu bằng dòng `% @chude:` riêng). Người dùng mở http://localhost:8000/ly-thuyet/import, dán hoặc tải file, chọn "Thêm vào sau lý thuyết", để nháp.
4. Báo người dùng: bảng chủ đề (số khối theo loại, dạng đã phủ, lỗi), nhắc bật môn Tiếng Anh trên thanh đầu, duyệt ở /ly-thuyet rồi tạo chuyên đề ở /chuyen-de. Bài tập chuyên đề lấy từ câu ĐÃ DUYỆT (cụm đoạn văn lấy trọn cụm): dạng nào ít câu thì gợi ý chạy skill sinh-cau-tieng-anh cho dạng đó.

## Lưu ý

- Không bao giờ duyệt thẳng lý thuyết; không "Thay cả lý thuyết" khi chủ đề đã có khối, trừ khi người dùng bảo.
- Muốn lấy câu có sẵn làm ví dụ thì viết `\cauhoi{Q01234}` với mã câu thật (kiểm bằng `nhd show Q01234`); không bịa mã. Câu thuộc đoạn văn thì cả cụm đi theo, và cụm đó không làm bài tập trong chuyên đề nữa.
- Các khối đứng trước dòng `% @dang` đầu tiên là kiến thức chung của chủ đề.
