from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde import theory
from nganhangde.api import create_app
from nganhangde.compile import latex_available

EXAMPLES = Path(__file__).parent.parent / "examples"
PATH = "lop-11/goc-trong-khong-gian"

LESSON = r"""
\begin{dinhnghia}[Góc giữa hai mặt phẳng]
  Góc giữa hai mặt phẳng là góc giữa hai đường thẳng lần lượt vuông góc với hai mặt phẳng đó.
\end{dinhnghia}

% @dang: Góc nhị diện
\begin{phuongphap}
  Bước 1: xác định cạnh của góc nhị diện.
\end{phuongphap}
\begin{vidu}[Hình chóp đều]
  Tính số đo góc nhị diện $[S, BC, A]$.
  \begin{loigiai}
    Gọi $M$ là trung điểm $BC$ ...
  \end{loigiai}
\end{vidu}
"""

FOREIGN = r"""\documentclass{article}
\usepackage{amsmath}
\newtheorem{definition}{Định nghĩa}
\begin{document}
% @chude: Lớp 11 / Góc trong không gian
\section{Kiến thức cần nhớ}
Phần này nhắc lại các khái niệm.
\begin{definition}[Góc nhị diện $[P, d, Q]$]
  Hình gồm hai nửa mặt phẳng chung bờ.
  \begin{itemize}
    \item \begin{remark} lồng trong danh sách, giữ nguyên \end{remark}
  \end{itemize}
\end{definition}
\subsection{Dạng 4. Góc nhị diện}
\begin{example}
  Ví dụ một.
\end{example}
\cauhoi{Q-KHONG-CO}

% @chude: Lớp 10 / Vectơ
\begin{note}Hai vectơ bằng nhau khi cùng hướng và cùng độ dài.\end{note}
\end{document}
"""


def test_parse_lesson_and_round_trip():
    topic = theory.find_topic(PATH)
    r = theory.parse(LESSON, topic)
    assert not r.errors
    blocks = r.sections[0].blocks
    assert [(b.kind, b.dang) for b in blocks] == [
        ("dinhnghia", None), ("phuongphap", "Góc nhị diện"), ("vidu", "Góc nhị diện")]
    assert blocks[0].title == "Góc giữa hai mặt phẳng"
    assert blocks[2].content.startswith("Tính số đo") and "\\begin{loigiai}" in blocks[2].content
    again = theory.parse(theory.to_source(blocks), topic).sections[0].blocks
    assert [b.key() for b in again] == [b.key() for b in blocks]


def test_parse_foreign_file():
    r = theory.parse(FOREIGN)
    assert not r.errors
    a, b = r.sections
    assert a.topic["path"] == PATH and b.topic["path"] == "lop-10/vecto"
    assert [x.kind for x in a.blocks] == ["doan", "dinhnghia", "vidu", "vidu"]
    assert a.blocks[1].title == "Góc nhị diện $[P, d, Q]$"
    assert "\\begin{remark}" in a.blocks[1].content  # khối lồng trong danh sách không bị tách
    assert a.blocks[2].dang == "Góc nhị diện" and a.blocks[3].ref == "Q-KHONG-CO"
    assert b.blocks[0].kind == "luuy" and b.blocks[0].dang is None


def test_parse_errors():
    r = theory.parse("\\begin{dinhly} x \\end{dinhly}")
    assert "chưa có dòng % @chude" in r.errors[0][1]
    r = theory.parse("% @chude: Lớp 11 / Không có\n")
    assert "không có chủ đề" in r.errors[0][1]
    r = theory.parse("% @dang: Không có\n\\begin{dinhly}\nx\n", theory.find_topic(PATH))
    assert "không có dạng" in r.errors[0][1] and "thiếu \\end{dinhly}" in r.errors[1][1]
    assert r.errors[1][0] == 2


@pytest.fixture
def app(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    app = create_app(db_url)
    yield app
    app.state.engine.dispose()


def user(admin, app, name, role):
    assert admin.post("/api/users", json={"username": name, "password": "matkhau-" + name, "role": role}).status_code == 201
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": name, "password": "matkhau-" + name}).status_code == 200
    return c


def test_theory_api(app):
    admin = TestClient(app)
    login_admin(admin)
    source = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
    assert admin.post("/api/import/commit", json={"source": source, "status": "approved"}).status_code == 200
    code = admin.get("/api/questions").json()["items"][0]["code"]
    ed = user(admin, app, "ban-soan", "editor")
    hv = user(admin, app, "hoc-vien", "student")

    # soạn đề lưu được nhưng không tự duyệt
    assert ed.put("/api/theory/topic", json={"path": PATH, "source": LESSON, "approve": True}).status_code == 403
    r = ed.put("/api/theory/topic", json={"path": PATH, "source": LESSON + f"\n\\cauhoi{{{code}}}\n"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["added"] == 4 and all(b["status"] == "draft" for b in data["blocks"])
    assert data["blocks"][3]["question"]["code"] == code
    assert hv.get(f"/api/theory/topic?path={PATH}").json()["blocks"] == []
    assert PATH not in str(hv.get("/api/theory/topics").json())

    # admin duyệt; học viên thấy, không thấy mã nguồn và nhật ký
    assert ed.post("/api/theory/topic/approve", json={"path": PATH}).status_code == 403
    assert admin.post("/api/theory/topic/approve", json={"path": PATH}).json()["approved"] == 4
    seen = hv.get(f"/api/theory/topic?path={PATH}").json()
    assert len(seen["blocks"]) == 4 and "source" not in seen and "logs" not in seen
    assert hv.put("/api/theory/topic", json={"path": PATH, "source": ""}).status_code == 403
    topics = hv.get("/api/theory/topics").json()["grades"]
    assert any(t["path"] == PATH and t["approved"] == 4 for g in topics for t in g["topics"])

    # sửa một khối: khối khác giữ mã và trạng thái đã duyệt, khối sửa vào nháp
    src = admin.get(f"/api/theory/topic?path={PATH}").json()["source"]
    before = admin.get(f"/api/theory/topic?path={PATH}").json()["blocks"]
    r = ed.put("/api/theory/topic", json={"path": PATH, "source": src.replace("Bước 1", "Bước một")}).json()
    assert (r["added"], r["kept"], r["removed"]) == (1, 3, 1)
    assert [b["status"] for b in r["blocks"]] == ["approved", "draft", "approved", "approved"]
    assert r["blocks"][0]["code"] == before[0]["code"] and r["blocks"][1]["code"] != before[1]["code"]
    assert len(hv.get(f"/api/theory/topic?path={PATH}").json()["blocks"]) == 3
    log = r["logs"][0]
    assert log["action"] == "sua" and log["username"] == "ban-soan"
    assert "Bước 1" in admin.get(f"/api/theory/logs/{log['id']}").json()["before"]

    # trang soạn chủ đề không nhận chủ đề khác; lỗi trả dòng
    bad = ed.put("/api/theory/topic", json={"path": PATH, "source": "% @chude: Lớp 10 / Vectơ\nabc"})
    assert bad.status_code == 422 and "Import" in bad.json()["detail"]
    bad = ed.put("/api/theory/topic", json={"path": PATH, "source": "\n\\begin{dinhly}"})
    assert bad.status_code == 422 and bad.json()["detail"].startswith("dòng 2")

    # import nhiều chủ đề: xem trước rồi thêm vào cuối
    pv = ed.post("/api/theory/import/preview", json={"source": FOREIGN}).json()
    assert [s["topic"]["path"] for s in pv["sections"]] == [PATH, "lop-10/vecto"]
    assert pv["sections"][0]["existing"] == 4
    assert any("Q-KHONG-CO" in w["message"] for w in pv["warnings"])
    r = ed.post("/api/theory/import/commit", json={"source": FOREIGN, "filename": "goc.tex", "approve": True})
    assert r.status_code == 403
    r = ed.post("/api/theory/import/commit", json={"source": FOREIGN, "filename": "goc.tex", "only": [PATH]}).json()
    assert r["topics"] == [{"path": PATH, "ten": "Góc trong không gian", "added": 4, "kept": 0, "removed": 0}]
    blocks = admin.get(f"/api/theory/topic?path={PATH}").json()["blocks"]
    assert len(blocks) == 8 and blocks[-1]["source"] == "goc.tex"
    assert admin.get("/api/theory/topic?path=lop-10/vecto").json()["blocks"] == []

    # import thay thế cả chủ đề
    r = admin.post("/api/theory/import/commit",
                   json={"source": FOREIGN, "mode": "replace", "approve": True}).json()
    assert [(t["kept"], t["removed"]) for t in r["topics"]] == [(4, 4), (0, 0)]
    assert len(hv.get(f"/api/theory/topic?path={PATH}").json()["blocks"]) == 3  # câu không có trong ngân hàng bị ẩn


def test_theory_gen(app, monkeypatch):
    from sqlalchemy.orm import Session

    from nganhangde import aigen

    admin = TestClient(app)
    login_admin(admin)
    ed = user(admin, app, "ban-soan", "editor")
    # chủ đề đã có kiến thức chung và dạng Góc nhị diện
    assert admin.put("/api/theory/topic", json={"path": PATH, "source": LESSON, "approve": True}).status_code == 200

    # prompt: chỉ phần còn thiếu, kèm lý thuyết đã có để không viết lại
    p = ed.post("/api/theory/gen/prompt", json={"paths": [PATH], "examples": 1, "note": "Ví dụ hình lập phương"}).json()
    assert p["params"]["general"] is False and "Góc nhị diện" not in p["params"]["dang"]
    assert "   - Góc giữa hai đường thẳng" in p["user"] and "Hình chóp đều" in p["user"]
    assert "1 ví dụ có lời giải" in p["user"] and "hình lập phương" in p["user"]
    assert "\\begin{phuongphap}" in p["combined"]

    # dán kết quả (cách chép prompt): khối vào nháp, đứng đúng nhóm dạng bài
    output = "```latex\n\\begin{congthuc}[Thêm]\n$x$\n\\end{congthuc}\n% @dang: Góc giữa hai đường thẳng\n" \
             "\\begin{phuongphap}\nDời về cùng một điểm.\n\\end{phuongphap}\n```"
    r = ed.post("/api/theory/gen", json={"paths": [PATH], "mode": "manual", "output": output})
    assert r.status_code == 201, r.text
    b = r.json()[0]
    assert b["status"] == "done" and b["added"] == 2 and b["source"].startswith("AI #")
    blocks = admin.get(f"/api/theory/topic?path={PATH}").json()["blocks"]
    assert [(x["kind"], x["status"]) for x in blocks][:2] == [("dinhnghia", "approved"), ("congthuc", "draft")]
    assert blocks[2]["dang"] == "Góc giữa hai đường thẳng" and blocks[-1]["dang"] == "Góc nhị diện"
    assert admin.get(f"/api/theory/topic?path={PATH}").json()["logs"][0]["action"] == "ai"

    # kết quả sai định dạng: lần soạn lỗi, không đụng lý thuyết
    r = ed.post("/api/theory/gen", json={"paths": [PATH], "mode": "manual", "output": "% @dang: Sai\n\\begin{luuy}x"})
    assert r.json()[0]["status"] == "failed" and "không có dạng" in r.json()[0]["error"]

    # qua API: nhiều chủ đề một đợt, chủ đề đã đủ bị bỏ qua; worker gọi Claude
    seen = []

    def fake(system, user_prompt, model):
        seen.append(user_prompt)
        return "\\begin{dinhnghia}[Vectơ]\nĐoạn thẳng có hướng.\n\\end{dinhnghia}", {"input_tokens": 1,
                                                                                    "output_tokens": 1}

    monkeypatch.setattr(aigen, "CALLER", fake)
    full = {"paths": [PATH], "all_parts": True, "mode": "api"}
    assert len(ed.post("/api/theory/gen", json=full).json()) == 1
    r = ed.post("/api/theory/gen", json={"paths": ["lop-10/vecto", "lop-10/menh-de-va-tap-hop"], "mode": "api"})
    assert r.status_code == 201 and [x["status"] for x in r.json()] == ["pending", "pending"]
    with Session(app.state.engine) as s:
        assert aigen.run_pending(s) == 3
    assert any("Lý thuyết đã có" in u for u in seen)
    listed = ed.get("/api/theory/gen?path=lop-10/vecto").json()
    assert listed["batches"][0]["status"] == "done" and listed["batches"][0]["added"] == 1
    assert len(ed.get("/api/theory/gen").json()["batches"]) == 5
    assert ed.get("/api/gen/batches").json() == []  # không lẫn vào danh sách sinh câu hỏi
    one = ed.get(f"/api/theory/gen/{listed['batches'][0]['id']}").json()
    assert "Vectơ" in one["output"] and "Lớp 10 / Vectơ" in one["user_prompt"]


QS = r"""% @tags: Lớp 11 / Góc trong không gian / Góc nhị diện ; @level: NB
\begin{ex}
Số đo góc nhị diện thuộc đoạn nào?
\choice{\True $[0^\circ;180^\circ]$}{$[0^\circ;90^\circ]$}{$(0^\circ;90^\circ)$}{$[0^\circ;360^\circ)$}
\loigiai{Theo định nghĩa.}
\end{ex}
% @tags: Lớp 11 / Góc trong không gian / Góc nhị diện ; @level: NB
\begin{ex}
Cho hình lập phương $ABCD.A'B'C'D'$. Số đo góc nhị diện $[B, AA', D]$ bằng bao nhiêu độ?
\shortans{90}
\loigiai{$\widehat{BAD}=90^\circ$.}
\end{ex}
% @tags: Lớp 11 / Góc trong không gian ; @level: VD
\begin{ex}
Tính góc giữa hai mặt phẳng $(SBC)$ và $(ABC)$.
\loigiai{Lời giải tự luận.}
\end{ex}
"""


def test_topic_doc(app):
    from sqlalchemy.orm import Session

    from nganhangde import chuyende

    admin = TestClient(app)
    login_admin(admin)
    codes = admin.post("/api/import/commit", json={"source": QS, "status": "approved"}).json()["added"]
    lesson = LESSON + f"\n\\cauhoi{{{codes[1]}}}\n"
    assert admin.put("/api/theory/topic", json={"path": PATH, "source": lesson, "approve": True}).status_code == 200
    ed = user(admin, app, "ban-soan", "editor")
    hv = user(admin, app, "hoc-vien", "student")

    cfg = {"title": "Chuyên đề góc", "parts": [{"path": PATH, "general": True, "dang": ["Góc nhị diện", "Góc giữa hai mặt phẳng"]}],
           "levels": {"NB": 2}, "mixed": {"VD": 1}}
    av = ed.post("/api/topic-docs/availability", json=cfg).json()[0]
    assert av["general_theory"] == 1 and av["dang"][-1] == {"dang": "Góc nhị diện", "theory": 3,
                                                            "questions": {"NB": 2, "TH": 0, "VD": 0, "VDC": 0}}
    assert hv.post("/api/topic-docs", json=cfg).status_code == 403
    r = ed.post("/api/topic-docs", json=cfg)
    assert r.status_code == 201, r.text
    doc = r.json()
    t = doc["outline"][0]
    # câu đã làm ví dụ không lặp lại ở bài tập; dạng không có gì thì bỏ
    assert [d["name"] for d in t["dang"]] == ["Góc nhị diện"]
    assert [q["code"] for q in t["dang"][0]["exercises"]] == [codes[0]] and t["mixed"] == [codes[2]]
    assert any("Góc nhị diện" in n and "NB 1/2" in n for n in doc["notes"])
    assert doc["status"] == "pending" and doc["count"] == 2

    with Session(app.state.engine) as s:
        row = s.get(chuyende.TopicDoc, doc["id"])
        assert "\\dangbai{Dạng 1. Góc nhị diện}" in row.tex and "\\begin{vidu}[Hình chóp đều]" in row.tex
        assert "\\causo{1}" in row.tex and "Đáp án và lời giải" in row.tex and "& TL" in row.tex
        if latex_available():
            assert chuyende.run_pending(s) == 1
            s.refresh(row)
            assert row.status.value == "done", row.error
    if latex_available():
        pdf = ed.get(f"/api/topic-docs/{doc['id']}/chuyen-de.pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    z = ed.get(f"/api/topic-docs/{doc['id']}/chuyen-de.tex")
    assert z.status_code == 200 and z.content.startswith(b"PK")
    assert [d["id"] for d in ed.get("/api/topic-docs").json()] == [doc["id"]]

    # khoảng chữa bài sau bài tập tự luyện: giữ câu đã chọn, ví dụ và lời giải không có
    sp = ed.put(f"/api/topic-docs/{doc['id']}/chua", json={"size": "it"}).json()
    assert sp["config"]["chua"] == "it" and sp["outline"] == doc["outline"]
    with Session(app.state.engine) as s:
        tex = s.get(chuyende.TopicDoc, doc["id"]).tex
        assert tex.count("\\chuabai{") == 2 and "\\chuabai{2.5cm}" in tex
        if latex_available():
            assert chuyende.run_pending(s) == 1
            assert s.get(chuyende.TopicDoc, doc["id"]).status.value == "done"
    assert ed.put(f"/api/topic-docs/{doc['id']}/chua", json={"size": None}).json()["config"]["chua"] is None

    # chọn lại câu: vẫn đúng cấu hình; xoá chỉ admin
    again = ed.post(f"/api/topic-docs/{doc['id']}/refresh?reselect=true").json()
    assert again["status"] == "pending" and again["config"]["parts"] == doc["config"]["parts"]
    assert ed.delete(f"/api/topic-docs/{doc['id']}").status_code == 403
    assert admin.delete(f"/api/topic-docs/{doc['id']}").status_code == 204
    assert ed.get("/api/topic-docs").json() == []
    assert ed.post("/api/topic-docs", json={"parts": []}).status_code == 422


def test_question_links(app):
    from sqlalchemy.orm import Session

    admin = TestClient(app)
    login_admin(admin)
    codes = admin.post("/api/import/commit", json={"source": QS, "status": "approved"}).json()["added"]
    with Session(app.state.engine) as s:
        assert theory.question_links(s, codes) == {}
    admin.put("/api/theory/topic", json={"path": PATH, "source": LESSON, "approve": True})
    with Session(app.state.engine) as s:
        links = theory.question_links(s, codes + ["KHONG-CO"])
    assert links[codes[0]] == {"path": PATH, "ten": "Góc trong không gian", "dang": "Góc nhị diện"}
    assert links[codes[2]]["dang"] is None and "KHONG-CO" not in links

    # xem lại bài luyện: có liên kết lý thuyết
    hv = user(admin, app, "hoc-vien", "student")
    admin.put("/api/settings", json={"student_quick": True})
    a = hv.post("/api/attempts", json={"quick": {"tag": PATH, "mcq": 1, "tf": 0, "short": 0, "essay": 0}})
    assert a.status_code == 201, a.text
    aid = a.json()["id"]
    assert "theory_links" not in hv.get(f"/api/attempts/{aid}").json()
    hv.post(f"/api/attempts/{aid}/submit")
    assert hv.get(f"/api/attempts/{aid}").json()["theory_links"][codes[0]]["dang"] == "Góc nhị diện"


@pytest.mark.skipif(not latex_available(), reason="chưa cài latexmk/xelatex")
def test_phonetic_symbols_in_pdf(tmp_path):
    """Kí tự phiên âm không có trong Latin Modern phải in được (trước đây bị mất mà không báo lỗi)."""
    import shutil
    import subprocess

    import nganhangde

    for sty in ("nhd.sty", "nhd-hinh.sty"):
        shutil.copy(Path(nganhangde.__file__).parent / "templates" / sty, tmp_path)
    tex = tmp_path / "phienam.tex"
    ipa = "/ˈweðə(r)/ /θɔːt/ /ˌɪntəˈnæʃnəl/ /ˈmeʒə/ /dʒɑːb/ /kʌp/ /bɜːd/ /ɡʊd/ /hɒt/ /tʃɪp/ /ʃɪp/ ≈ λ"
    tex.write_text("\\documentclass[12pt]{article}\n\\usepackage{nhd}\n\\begin{document}\n"
                   f"{ipa} \\textbf{{{ipa}}} \\textit{{{ipa}}} \\underline{{ɪ}} $θ+λ≈1$\n\\end{{document}}\n", encoding="utf-8")
    # gọi thẳng xelatex vì compile_tex xoá file log khi biên dịch xong
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", tex.name], cwd=tmp_path, capture_output=True)
    log = tex.with_suffix(".log").read_text(errors="replace")
    assert r.returncode == 0, log[-2000:]
    assert "Missing character" not in log
