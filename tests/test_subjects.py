"""Môn học: khung Tiếng Anh, lọc câu / ghép đề / luyện nhanh theo môn, prompt Claude theo môn."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde import subjects, theory
from nganhangde.api import create_app

EXAMPLES = Path(__file__).parent.parent / "examples"

ENGLISH = r"""
% @tags: Tiếng Anh 12 / Ngữ pháp / Đảo ngữ / Chọn đáp án đúng ; @level: TH
\begin{ex}
  Not until the end of the meeting \underline{\hspace{2cm}} the real reason for his resignation.
  \choice{he revealed}{\True did he reveal}{he did reveal}{revealed he}
  \loigiai{Đảo ngữ với Not until: trợ động từ đứng trước chủ ngữ.}
\end{ex}

% @tags: Tiếng Anh 12 / Ngữ pháp / Đảo ngữ / Chọn đáp án đúng ; @level: TH
\begin{ex}
  Hardly \underline{\hspace{2cm}} home when it started to rain.
  \choice{I had got}{\True had I got}{I got}{did I get}
  \loigiai{Hardly + had + S + V3 ... when ...}
\end{ex}

% @tags: IELTS / Từ vựng và ngữ pháp / Từ vựng học thuật / Paraphrase ; @level: NB
\begin{ex}
  Choose the word closest in meaning to "significant".
  \choice{\True considerable}{tiny}{casual}{rapid}
  \loigiai{significant = considerable: đáng kể.}
\end{ex}
"""


@pytest.fixture
def client(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    app = create_app(db_url)
    with TestClient(app) as c:
        login_admin(c)
        math = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
        assert c.post("/api/import/commit", json={"source": math}).status_code == 200
        r = c.post("/api/import/commit", json={"source": ENGLISH, "status": "approved"})
        assert r.status_code == 200, r.text
        yield c
    app.state.engine.dispose()


def test_subject_of_paths():
    assert subjects.of_path("lop-12/vecto") == "Toán"
    assert subjects.of_path("Tiếng Anh 12 / Ngữ pháp") == "Tiếng Anh"
    assert subjects.of_path("ielts/reading") == "Tiếng Anh"
    assert subjects.of_paths(["lop-10", "tieng-anh-10/ngu-am"]) == "Tiếng Anh"
    assert subjects.normalize("anh") == "Tiếng Anh" and subjects.normalize("x") is None


def test_subjects_endpoint_and_filters(client):
    subs = client.get("/api/subjects").json()
    assert [s["ten"] for s in subs] == ["Toán", "Tiếng Anh"]
    assert "ielts" in subs[1]["roots"] and "lop-12" in subs[0]["roots"]

    total = client.get("/api/questions").json()["total"]
    anh = client.get("/api/questions", params={"mon": "Tiếng Anh"}).json()
    toan = client.get("/api/questions", params={"mon": "Toán"}).json()
    assert anh["total"] == 3 and toan["total"] == total - 3
    assert {i["code"] for i in anh["items"]}.isdisjoint(i["code"] for i in toan["items"])

    ov = client.get("/api/overview").json()
    assert ov["by_mon"]["Tiếng Anh"]["total"]["approved"] == 3
    assert {g["mon"] for g in ov["grades"]} == {"Toán", "Tiếng Anh"}


def test_exam_any_tag_stays_in_subject(client):
    sec = {"name": "I", "type": "mcq", "pick": [{"count": 1}]}
    a = client.post("/api/exams/availability", json={"sections": [sec], "mon": "Tiếng Anh"}).json()
    assert a["sections"][0]["rows"] == [3]
    exam = client.post("/api/exams", json={"title": "Đề Anh", "mon": "Tiếng Anh", "sections": [
        {**sec, "pick": [{"count": 3}]}]})
    assert exam.status_code == 201, exam.text
    e = exam.json()
    assert e["mon"] == "Tiếng Anh"
    stems = [q["stem"] for q in e["variants"][0]["data"]["sections"][0]["questions"]]
    assert all("$" not in s for s in stems)
    # đề cũ (không có môn) là đề Toán
    old = client.post("/api/exams", json={"title": "Đề Toán", "sections": [
        {"name": "I", "type": "mcq", "pick": [{"tag": "lop-12", "count": 1}]}]}).json()
    assert old["mon"] == "Toán"

    q = client.post("/api/attempts", json={"quick": {"mon": "Tiếng Anh", "mcq": 3}})
    assert q.status_code == 201, q.text
    assert client.post("/api/attempts", json={"quick": {"mon": "Tiếng Anh", "mcq": 4}}).status_code == 422


def test_english_prompts(client):
    p = {"grade": "Tiếng Anh 12", "topic": "Đảo ngữ", "level": "TH", "type": "mcq", "count": 2,
         "figure": True}
    r = client.post("/api/gen/prompt", json=p).json()
    assert "giáo viên Tiếng Anh" in r["system"] and "TIẾNG VIỆT" in r["system"]
    assert "Tiếng Anh 12 / Ngữ pháp / Đảo ngữ" in r["user"]
    assert "TikZ" not in r["user"] and "Hình vẽ" not in r["user"]
    assert client.post("/api/gen/prompt", json={**p, "param": True}).status_code == 422
    mixed = [p, {"grade": "Lớp 12", "topic": "Vectơ trong không gian", "level": "NB", "type": "mcq", "count": 1}]
    assert client.post("/api/gen/prompt/multi", json={"rows": mixed}).status_code == 422
    math = client.post("/api/gen/prompt", json=mixed[1]).json()
    assert "giáo viên Toán" in math["system"]

    t = client.post("/api/theory/gen/prompt", json={"paths": ["tieng-anh-12/ngu-phap/dao-ngu"]}).json()
    assert "cautruc" in t["system"] and "cấu trúc" in t["user"]


def test_english_theory_kinds():
    topic = theory.find_topic("tieng-anh-12/ngu-phap/dao-ngu")
    assert topic is not None
    src = ("\\begin{structure}[Not until] Not until + mốc thời gian + trợ động từ + S + V \\end{structure}\n"
           "\\begin{cachdung} Nhấn mạnh thời điểm. \\end{cachdung}\n"
           "\\begin{vocabulary} reveal (v): tiết lộ \\end{vocabulary}")
    r = theory.parse(src, topic)
    kinds = [b.kind for s in r.sections for b in s.blocks]
    assert kinds == ["cautruc", "cachdung", "tuvung"]
