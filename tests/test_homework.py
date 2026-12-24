"""Bài tập về nhà: gắn đề trong kho vào buổi học (tự mở cho học viên của lớp), hạn làm, kết quả từng học viên;
gắn chuyên đề; học viên xem lớp của mình."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde import classes
from nganhangde.api import create_app
from nganhangde.models import BuildStatus, TopicDoc

EXAMPLES = Path(__file__).parent.parent / "examples"
EXAM = {"title": "Đề luyện Vectơ", "variants": 1, "seed": 3,
        "sections": [{"name": "PHẦN I", "type": "mcq", "pick": [{"tag": "lop-12", "count": 2}]}]}


@pytest.fixture
def app(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    monkeypatch.setattr(classes, "today", lambda: date(2026, 12, 22))
    app = create_app(db_url)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def admin(app):
    with TestClient(app) as c:
        login_admin(c)
        source = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
        assert c.post("/api/import/commit", json={"source": source, "status": "approved"}).status_code == 200
        yield c


def student_client(admin, app, username):
    r = admin.post("/api/users", json={"username": username, "password": "matkhau-" + username, "role": "student"})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": username, "password": "matkhau-" + username}).status_code == 200
    return c, r.json()["id"]


def test_homework_exam_and_topic_doc(admin, app, tmp_path):
    exam_id = admin.post("/api/exams", json=EXAM).json()["id"]
    other_exam = admin.post("/api/exams", json={**EXAM, "title": "Đề khác"}).json()["id"]
    cls = admin.post("/api/classes", json={"name": "Toán 12A", "start_date": "2026-12-01", "price": 200000,
                                           "schedule": [{"wd": 1, "start": "18:00", "end": "19:30"},
                                                        {"wd": 3, "start": "18:00", "end": "19:30"}]}).json()
    an, an_uid = student_client(admin, app, "hv-an")
    binh, binh_uid = student_client(admin, app, "hv-binh")
    ngoai, _ = student_client(admin, app, "hv-ngoai")  # học viên không thuộc lớp
    r = admin.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": "An", "user_id": an_uid}, "joined": "2026-12-01"})
    admin.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": "Bình", "user_id": binh_uid}, "joined": "2026-12-01"})
    admin.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": "Chi"}, "joined": "2026-12-01"})
    rows = {x["day"]: x["id"] for x in admin.get("/api/class-calendar", params={"start": "2026-12-01", "end": "2026-12-31"}).json()}

    # trước khi giao: học viên không thấy đề chưa mở
    assert an.get("/api/exams").json() == []
    assert an.post("/api/attempts", json={"exam_id": exam_id}).status_code == 404

    # giao đề buổi 15/12 (thứ 3): hạn mặc định là buổi kế tiếp 17/12
    s = admin.put(f"/api/class-sessions/{rows['2026-12-15']}", json={"exam_id": exam_id, "homework": "Làm đề trước buổi sau"}).json()
    assert [e["title"] for e in s["exams"]] == ["Đề luyện Vectơ"] and s["due_date"] == "2026-12-17"
    assert s["exam_ids"] == [exam_id]
    assert {x["name"]: x["linked"] for x in s["attendance"]} == {"An": True, "Bình": True, "Chi": False}
    # đổi hạn
    s = admin.put(f"/api/class-sessions/{rows['2026-12-15']}", json={"due_date": "2099-12-31"}).json()
    assert s["due_date"] == "2099-12-31"
    assert admin.put(f"/api/class-sessions/{rows['2026-12-17']}", json={"exam_id": 99999}).status_code == 422
    assert admin.put(f"/api/class-sessions/{rows['2026-12-17']}", json={"exam_ids": [exam_id, 99999]}).status_code == 422

    # học viên của lớp thấy và làm được đề dù đề chưa mở chung; học viên ngoài lớp thì không
    assert [e["id"] for e in an.get("/api/exams").json()] == [exam_id]
    assert an.get(f"/api/exams/{exam_id}").status_code == 200
    assert ngoai.get("/api/exams").json() == []
    assert ngoai.post("/api/attempts", json={"exam_id": exam_id}).status_code == 404
    assert an.post("/api/attempts", json={"exam_id": other_exam}).status_code == 404
    # giao thêm đề thứ hai cùng buổi (nhiều đề): học viên thấy cả hai, hạn giữ nguyên
    s = admin.put(f"/api/class-sessions/{rows['2026-12-15']}", json={"exam_ids": [exam_id, other_exam, exam_id]}).json()
    assert s["exam_ids"] == [exam_id, other_exam] and s["due_date"] == "2099-12-31"
    assert sorted(e["id"] for e in an.get("/api/exams").json()) == sorted([exam_id, other_exam])
    a = an.post("/api/attempts", json={"exam_id": exam_id})
    assert a.status_code == 201, a.text
    assert an.post(f"/api/attempts/{a.json()['id']}/submit", json={"answers": {}}).status_code == 200

    s = admin.get(f"/api/class-sessions/{rows['2026-12-15']}").json()
    names = {str(x["student_id"]): x["name"] for x in s["attendance"]}
    hw = {names[k]: v for k, v in s["exams"][0]["results"].items()}
    assert not any(v["done"] for v in s["exams"][1]["results"].values())
    assert hw["An"]["done"] and hw["An"]["n"] == 1 and hw["An"]["best"] is not None and not hw["An"]["late"]
    assert hw["Bình"] == {"linked": True, "done": False}

    # chuyên đề gắn vào buổi: học viên của lớp xem được PDF, người ngoài lớp thì không
    from sqlalchemy.orm import Session

    pdf = tmp_path / "cd.pdf"
    pdf.write_bytes(b"%PDF-1.4 thu")
    with Session(app.state.engine) as db:
        doc = TopicDoc(title="Chuyên đề Vectơ", status=BuildStatus.DONE, pdf_path=str(pdf))
        db.add(doc)
        db.commit()
        doc_id = doc.id
    assert an.get(f"/api/topic-docs/{doc_id}/chuyen-de.pdf").status_code == 404
    s = admin.put(f"/api/class-sessions/{rows['2026-12-17']}", json={"topic_doc_ids": [doc_id]}).json()
    assert s["topic_docs"][0]["title"] == "Chuyên đề Vectơ" and s["topic_docs"][0]["has_pdf"]
    assert an.get(f"/api/topic-docs/{doc_id}/chuyen-de.pdf").status_code == 200
    assert ngoai.get(f"/api/topic-docs/{doc_id}/chuyen-de.pdf").status_code == 404

    # trang "Lớp của tôi"
    me = an.get("/api/my-classes").json()
    assert me["linked"] and [c["name"] for c in me["classes"]] == ["Toán 12A"]
    by_day = {x["day"]: x for x in me["sessions"]}
    ex = {e["id"]: e for e in by_day["2026-12-15"]["exams"]}
    assert ex[exam_id]["result"]["done"] and ex[other_exam]["result"] is None
    assert by_day["2026-12-15"]["homework"] == "Làm đề trước buổi sau"
    assert by_day["2026-12-17"]["topic_docs"][0]["pdf"] == f"/api/topic-docs/{doc_id}/chuyen-de.pdf"
    assert "updated_by" not in by_day["2026-12-15"]
    assert ngoai.get("/api/my-classes").json() == {"linked": False, "classes": [], "sessions": []}
    assert admin.get("/api/my-classes").status_code == 403

    # bỏ giao đề: học viên không còn thấy đề
    s = admin.put(f"/api/class-sessions/{rows['2026-12-15']}", json={"exam_ids": []}).json()
    assert s["exams"] == [] and s["due_date"] is None
    assert an.get("/api/exams").json() == []
