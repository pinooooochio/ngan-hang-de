"""Đoạn văn dùng chung: soạn, lưu, sửa cả cụm, ghép đề lấy nguyên cụm, đánh số liên tục, PDF."""

import re

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde.api import create_app
from nganhangde.parser import parse_text

TAGS = "Tiếng Anh 12 / Đọc hiểu / Điền từ vào đoạn văn / Thông báo, quảng cáo"


def cloze(word: str, n: int = 3) -> str:
    """Một cụm điền từ có n chỗ trống; `word` làm đoạn văn khác nhau."""
    blanks = " ".join(f"The {word} number {k} is \\cho{{{k}}} here." for k in range(1, n + 1))
    qs = "\n".join(
        f"\\begin{{ex}}\n  \\choice{{\\True a{k}}}{{b{k}}}{{c{k}}}{{d{k}}}\n  \\loigiai{{Giải thích {k}.}}\n\\end{{ex}}"
        for k in range(1, n + 1))
    return (f"% @tags: {TAGS} ; @level: TH\n"
            f"\\begin{{doanvan}}[Read the following {word} and choose the best option.]\n{blanks}\n\n{qs}\n\\end{{doanvan}}\n")


SINGLE = r"""
% @tags: Tiếng Anh 12 / Ngữ pháp / Đảo ngữ / Chọn đáp án đúng ; @level: NB
\begin{ex}
  Hardly \underline{\hspace{2cm}} home when it started to rain.
  \choice{I had got}{\True had I got}{I got}{did I get}
  \loigiai{Hardly + had + S + V3.}
\end{ex}
"""


@pytest.fixture
def client(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    app = create_app(db_url)
    with TestClient(app) as c:
        login_admin(c)
        c.app_ref = app
        yield c
    app.state.engine.dispose()


def test_parse_passage_defaults_and_blanks():
    qs = parse_text(cloze("notice", 2).replace("\\cho{2}", "\\cho{5}"))
    assert [q.passage_pos for q in qs] == [1, 2]
    assert qs[0].passage is qs[1].passage and qs[0].passage.size == 2
    assert qs[0].tags == [TAGS.split(" / ")] and qs[0].level.value == "TH"
    assert qs[0].ok and not qs[0].stem  # câu điền từ chỉ có phương án
    assert any("chỗ trống 5" in w for w in qs[0].warnings)
    # cùng phương án nhưng khác đoạn văn: không trùng nội dung
    other = parse_text(cloze("leaflet", 2))
    assert other[0].content_hash() != qs[0].content_hash()


def test_import_edit_and_exam(client):
    src = cloze("notice") + cloze("leaflet") + SINGLE
    r = client.post("/api/import/commit", json={"source": src, "status": "approved"})
    assert len(r.json()["added"]) == 7, r.text
    items = client.get("/api/questions", params={"mon": "Tiếng Anh", "limit": 50}).json()["items"]
    codes = {i["passage"]["code"] for i in items if i["passage"]}
    assert len(codes) == 2
    code = sorted(codes)[0]
    # nhập lại cùng file: trùng hết, không tạo đoạn mới
    again = client.post("/api/import/commit", json={"source": src}).json()
    assert again["added"] == [] and again["duplicates"] == 7

    p = client.get(f"/api/passages/{code}").json()
    assert len(p["members"]) == 3 and p["source"].startswith(f"% @doanvan: {code}")
    # sửa đoạn văn, bỏ câu cuối, thêm một câu mới
    src2 = p["source"].replace("is \\cho{1} here", "is clearly \\cho{1} here")
    last = p["members"][2]["code"]
    src2 = re.sub(r"% @tags[^\n]*@id: " + last + r"[^\n]*\n\\begin\{ex\}.*?\\end\{ex\}\n", "", src2, flags=re.S)
    src2 = src2.replace("\\end{doanvan}", "\\begin{ex}\n\\choice{\\True x}{y}{z}{w}\n\\end{ex}\n\\end{doanvan}")
    r = client.put(f"/api/passages/{code}", json={"source": src2})
    assert r.status_code == 200, r.text
    p2 = r.json()
    assert "clearly" in p2["content"] and len(p2["members"]) == 3
    assert p2["members"][2]["status"] == "draft" and p2["members"][2]["code"] != last
    assert client.get(f"/api/questions/{last}").json()["passage"] is None
    bad = client.put(f"/api/passages/{code}", json={"source": SINGLE})
    assert bad.status_code == 422

    # ghép đề: dòng "Mọi thẻ" 7 câu = 2 cụm (2 + 3 câu đã duyệt) + 2 câu lẻ -> phải lấy nguyên cụm
    client.post("/api/import/commit", json={"source": SINGLE.replace("Hardly", "Scarcely"), "status": "approved"})
    exam = client.post("/api/exams", json={"title": "Đề Anh", "mon": "Tiếng Anh", "variants": 2, "sections": [
        {"name": "Phần một", "type": "mcq", "pick": [{"tag": "tieng-anh-12/ngu-phap", "count": 1}]},
        {"name": "Phần hai", "type": "mcq", "pick": [{"tag": "tieng-anh-12/doc-hieu", "count": 5}]},
    ]})
    assert exam.status_code == 201, exam.text
    data = exam.json()["variants"][0]["data"]
    s2 = data["sections"][1]["questions"]
    assert [q["number"] for q in s2] == [2, 3, 4, 5, 6]  # đánh số liên tục từ phần một
    firsts = [q for q in s2 if q.get("passage")]
    assert len(firsts) == 2
    for f in firsts:  # câu của cụm liền nhau, chỗ trống mang số câu thật
        group = [q for q in s2 if q.get("group") == f["group"]]
        assert [q["pos"] for q in group] == sorted(q["pos"] for q in group)
        nums = re.findall(r"\\cho\{(\d+)\}", f["passage"]["content"])
        assert [int(n) for n in nums][: len(group)] == [q["number"] for q in group][: len(nums)]

    # không ghép vừa: cần 4 câu đọc hiểu, chỉ còn cụm 2 và 3 câu (xoá câu đã tách ra)
    assert client.delete(f"/api/questions/{last}").status_code in (200, 204)
    bad = client.post("/api/exams", json={"title": "x", "mon": "Tiếng Anh", "sections": [
        {"name": "I", "type": "mcq", "pick": [{"tag": "tieng-anh-12/doc-hieu", "count": 4}]}]})
    assert bad.status_code == 422 and "cả cụm" in bad.json()["detail"]

    # luyện đề: đoạn văn đi kèm, không lộ đáp án
    eid = exam.json()["id"]
    client.put(f"/api/exams/{eid}/publish", json={"published": True})
    a = client.post("/api/attempts", json={"exam_id": eid, "variant": "101"})
    assert a.status_code == 201, a.text
    qs = a.json()["data"]["sections"][1]["questions"]
    assert any(q.get("passage") for q in qs) and all("correct" not in c for q in qs for c in q["choices"])


def test_passage_pdf(client):
    from nganhangde.compile import latex_available

    if not latex_available():
        pytest.skip("không có XeLaTeX")
    client.post("/api/import/commit", json={"source": cloze("notice"), "status": "approved"})
    exam = client.post("/api/exams", json={"title": "Đề Anh", "mon": "Tiếng Anh", "sections": [
        {"name": "I", "type": "mcq", "pick": [{"count": 3}]}]}).json()
    from nganhangde import builds
    from sqlalchemy.orm import Session

    with Session(client.app_ref.state.engine) as s:
        builds.run_pending(s)
    files = client.get(f"/api/exams/{exam['id']}").json()["files"]
    assert files and all(f["status"] == "done" for f in files), files


def test_ai_manual_batch_keeps_passage(client):
    params = {"grade": "Tiếng Anh 12", "topic": "Điền từ vào đoạn văn", "level": "TH",
              "type": "mcq", "count": 4}
    prompt = client.post("/api/gen/prompt", json=params)
    assert prompt.status_code == 200, prompt.text
    assert "doanvan" in prompt.json()["system"]
    out = cloze("notice").replace("% @tags:", "% @doanvan: D-999999 ; @tags:") + SINGLE.replace("Hardly", "Scarcely")
    r = client.post("/api/gen/batches", json={"params": params, "mode": "manual", "output": out})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["n_added"] == 4, b["items"]
    codes = [it["code"] for it in b["items"]]
    qs = [client.get(f"/api/questions/{c}").json() for c in codes]
    p = qs[0]["passage"]
    assert p and p["code"] != "D-999999" and [q["passage"]["pos"] for q in qs[:3]] == [1, 2, 3]
    assert qs[3]["passage"] is None
    assert all(q["status"] == "draft" for q in qs)


def test_topic_doc_takes_whole_clusters(client):
    from sqlalchemy.orm import Session

    from nganhangde import chuyende
    from nganhangde.compile import latex_available

    src = cloze("notice") + cloze("leaflet") + cloze("poster", 2)
    codes = client.post("/api/import/commit", json={"source": src, "status": "approved"}).json()["added"]
    path = "Tiếng Anh 12 / Điền từ vào đoạn văn"
    lesson = ("% @chude\n\\begin{cachdung}[Lượng từ]\nAll + danh từ số nhiều.\n\\end{cachdung}\n"
              f"% @dang: Thông báo, quảng cáo\n\\cauhoi{{{codes[6]}}}\n")
    r = client.put("/api/theory/topic", json={"path": path, "source": lesson, "approve": True})
    assert r.status_code == 200, r.text
    cfg = {"title": "Chuyên đề điền từ", "parts": [{"path": path, "general": True, "dang": ["Thông báo, quảng cáo"]}],
           "levels": {"TH": 4}}
    r = client.post("/api/topic-docs", json=cfg)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["mon"] == "Tiếng Anh"
    ex = doc["outline"][0]["dang"][0]["exercises"]
    # câu ví dụ (cụm poster) không làm bài tập; 4 câu không ghép vừa cụm 3 nên lấy 2 cụm, ghi chú lại
    assert len(ex) == 6 and codes[6] not in [q["code"] for q in ex]
    assert any("cả cụm" in n for n in doc["notes"]), doc["notes"]
    with Session(client.app_ref.state.engine) as s:
        row = s.get(chuyende.TopicDoc, doc["id"])
        assert row.tex.count("\\begin{doanvan}") == 3 and "\\begin{cachdung}[Lượng từ]" in row.tex
        assert "\\cho{4}" in row.tex and "\\cho{6}" in row.tex
        if latex_available():
            assert chuyende.run_pending(s) == 1
            s.refresh(row)
            assert row.status.value == "done", row.error


TFNG = r"""
% @tags: IELTS / Reading / True / False / Not Given ; @level: TH
\begin{doanvan}[Do the following statements agree with the information given in the passage?]
Honeybees communicate the location of food through a waggle dance.

\begin{ex}
  Honeybees use dance to share where food is.
  \choice{\True TRUE}{FALSE}{NOT GIVEN}
  \loigiai{Đoạn văn nói rõ ong dùng điệu nhảy để báo vị trí thức ăn.}
\end{ex}
\begin{ex}
  Honeybees dance only in summer.
  \choice{TRUE}{FALSE}{\True NOT GIVEN}
  \loigiai{Đoạn văn không nhắc tới mùa.}
\end{ex}
\end{doanvan}
"""


def test_three_choice_tfng_keeps_order(client):
    qs = parse_text(TFNG)
    assert [len(q.choices) for q in qs] == [3, 3] and all(q.ok for q in qs)
    assert all(c.pinned for q in qs for c in q.choices)
    other = parse_text(r"""
\begin{ex}
  Pick one.
  \choice{\True red}{green}{blue}
\end{ex}
\begin{ex}
  Pick two.
  \choice{\True red}{green}
\end{ex}
""")
    assert other[0].ok and not any(c.pinned for c in other[0].choices)
    assert not other[1].ok

    codes = client.post("/api/import/commit", json={"source": TFNG, "status": "approved"}).json()["added"]
    assert len(codes) == 2
    exam = client.post("/api/exams", json={"title": "IELTS", "mon": "Tiếng Anh", "variants": 3, "sections": [
        {"name": "Reading", "type": "mcq", "pick": [{"count": 2}]}]})
    assert exam.status_code == 201, exam.text
    detail = client.get(f"/api/exams/{exam.json()['id']}").json()
    for v in detail["variants"]:
        for q in v["data"]["sections"][0]["questions"]:
            assert [c["content"] for c in q["choices"]] == ["TRUE", "FALSE", "NOT GIVEN"]
    from nganhangde.compile import latex_available

    if latex_available():
        from sqlalchemy.orm import Session

        from nganhangde import builds

        with Session(client.app_ref.state.engine) as s:
            builds.run_pending(s)
        files = client.get(f"/api/exams/{exam.json()['id']}").json()["files"]
        assert files and all(f["status"] == "done" for f in files), files


def test_slash_in_curriculum_name_is_one_tag(client):
    from nganhangde.parser import split_tags

    path = "IELTS / Reading / Đọc hiểu thông tin / True / False / Not Given"
    assert split_tags(path) == [["IELTS", "Reading", "Đọc hiểu thông tin", "True / False / Not Given"]]
    # câu cũ bị tách thành ba tầng thẻ: khởi động / nút Ghép lại sửa
    from sqlalchemy.orm import Session

    from nganhangde import bank

    code = client.post("/api/import/commit", json={"source": TFNG.replace(
        "IELTS / Reading / True / False / Not Given", "IELTS / Reading / Đọc hiểu thông tin / True / False / Not Given"),
        "status": "approved"}).json()["added"][0]
    q = client.get(f"/api/questions/{code}").json()
    assert q["tags"][0]["names"][-1] == "True / False / Not Given"
    with Session(client.app_ref.state.engine) as s:
        qq = bank.get_question(s, code)
        qq.tags = [bank.get_or_create_path(s, ["IELTS", "Reading", "Đọc hiểu thông tin", "True", "False", "Not Given"])]
        s.commit()
        fixed = bank.repair_split_tags(s)
        assert any(c["code"] == code for c in fixed)
        assert bank.tag_names(bank.get_question(s, code).tags[0])[-1] == "True / False / Not Given"


def test_pick_whole_passages(client):
    src = cloze("notice", 6) + cloze("leaflet", 7) + cloze("poster", 6) + SINGLE
    assert len(client.post("/api/import/commit", json={"source": src, "status": "approved"}).json()["added"]) == 20
    tag = "tieng-anh-12/doc-hieu"
    pc = client.get("/api/exams/pick-counts", params={"type": "mcq"}).json()
    assert pc[tag]["doan"] == 3 and pc[tag]["le"] == 0 and pc["tieng-anh-12"]["le"] == 1
    av = client.post("/api/exams/availability", json={"mon": "Tiếng Anh", "sections": [
        {"type": "mcq", "pick": [{"tag": tag, "passages": 1}]}]}).json()
    assert av["sections"][0]["rows"] == [3]
    exam = client.post("/api/exams", json={"title": "Đọc hiểu", "mon": "Tiếng Anh", "sections": [
        {"name": "I", "type": "mcq", "pick": [{"tag": tag, "passages": 2}]}]})
    assert exam.status_code == 201, exam.text
    qs = exam.json()["variants"][0]["data"]["sections"][0]["questions"]
    groups = {q["group"] for q in qs}
    assert len(groups) == 2 and len(qs) in (12, 13)
    bad = client.post("/api/exams", json={"title": "x", "mon": "Tiếng Anh", "sections": [
        {"name": "I", "type": "mcq", "pick": [{"tag": tag, "passages": 4}]}]})
    assert bad.status_code == 422 and "đoạn văn" in bad.json()["detail"]
