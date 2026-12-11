"""Thư mục xếp đề thi và chuyên đề: nhiều cấp, mỗi mục một thư mục, riêng từng môn."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde.api import create_app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture
def client(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    app = create_app(db_url)
    with TestClient(app) as c:
        login_admin(c)
        c.app_ref = app
        yield c
    app.state.engine.dispose()


def make_exam(c, title, **kw):
    r = c.post("/api/exams", json={"title": title, "sections": [{"name": "I", "type": "mcq", "pick": [{"count": 2}]}], **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_folder_tree_and_moves(client):
    c = client
    src = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
    assert c.post("/api/import/commit", json={"source": src, "status": "approved"}).status_code == 200

    gt = c.post("/api/folders", json={"kind": "de", "mon": "Toán", "name": "Giải tích 1"}).json()
    ck = c.post("/api/folders", json={"kind": "de", "mon": "Toán", "name": "Cuối kì", "parent_id": gt["id"]}).json()
    sub = c.post("/api/folders", json={"kind": "de", "mon": "Toán", "name": "Năm 2026", "parent_id": ck["id"]}).json()
    en = c.post("/api/folders", json={"kind": "de", "mon": "Tiếng Anh", "name": "IELTS"}).json()

    e1 = make_exam(c, "Đề 1", folder_id=sub["id"])
    e2 = make_exam(c, "Đề 2")
    assert e1["folder_id"] == sub["id"] and e2["folder_id"] is None
    assert "folder_id" not in e1["config"]

    tree = c.get("/api/folders", params={"kind": "de", "mon": "Toán"}).json()
    assert [(f["name"], f["depth"], f["n"], f["total"]) for f in tree] == [
        ("Giải tích 1", 0, 0, 1), ("Cuối kì", 1, 0, 1), ("Năm 2026", 2, 1, 1)]
    listed = {e["id"]: e for e in c.get("/api/exams").json()}
    assert listed[e1["id"]]["folder"] == ["Giải tích 1", "Cuối kì", "Năm 2026"] and listed[e2["id"]]["folder"] == []

    # chuyển đề sang thư mục khác (mỗi đề một thư mục), bỏ ra, sai môn
    assert c.put(f"/api/exams/{e2['id']}/folder", json={"folder_id": ck["id"]}).json()["folder_id"] == ck["id"]
    assert c.put(f"/api/exams/{e2['id']}/folder", json={"folder_id": None}).json()["folder_id"] is None
    assert c.put(f"/api/exams/{e2['id']}/folder", json={"folder_id": en["id"]}).status_code == 422
    assert c.put(f"/api/exams/{e2['id']}/folder", json={"folder_id": 999}).status_code == 422

    # đổi tên, chuyển thư mục; không cho vào chính nó / thư mục con
    assert c.put(f"/api/folders/{gt['id']}", json={"parent_id": sub["id"]}).status_code == 422
    assert c.put(f"/api/folders/{ck['id']}", json={"name": "Thi cuối kì"}).json()["parent_id"] == gt["id"]
    assert c.put(f"/api/folders/{sub['id']}", json={"parent_id": None}).json()["parent_id"] is None
    assert c.put(f"/api/folders/{sub['id']}", json={"parent_id": en["id"]}).status_code == 422

    # xoá: thư mục con và đề lên cấp cha
    assert c.put(f"/api/folders/{sub['id']}", json={"parent_id": ck["id"]}).status_code == 200
    r = c.delete(f"/api/folders/{ck['id']}").json()
    assert r == {"moved": 0, "subfolders": 1}
    tree = c.get("/api/folders", params={"kind": "de", "mon": "Toán"}).json()
    assert [(f["name"], f["depth"]) for f in tree] == [("Giải tích 1", 0), ("Năm 2026", 1)]
    c.delete(f"/api/folders/{sub['id']}")
    assert {e["id"]: e for e in c.get("/api/exams").json()}[e1["id"]]["folder_id"] == gt["id"]

    # tạo nhanh theo khung chương trình của môn, không trùng tên
    made = c.post("/api/folders/quick", json={"kind": "de", "mon": "Toán"}).json()["created"]
    assert "Lớp 12" in made and "Giải tích 1" not in made and "IELTS" not in made
    assert c.post("/api/folders/quick", json={"kind": "de", "mon": "Toán"}).json()["created"] == []

    # thư mục chuyên đề tách khỏi thư mục kho đề
    assert c.get("/api/folders", params={"kind": "chuyende", "mon": "Toán"}).json() == []
    cd = c.post("/api/folders", json={"kind": "chuyende", "mon": "Toán", "name": "Hình học không gian"}).json()
    assert c.put(f"/api/exams/{e2['id']}/folder", json={"folder_id": cd["id"]}).status_code == 422


def test_student_sees_folder_path(client):
    c = client
    src = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
    c.post("/api/import/commit", json={"source": src, "status": "approved"})
    f = c.post("/api/folders", json={"kind": "de", "mon": "Toán", "name": "Thi thử"}).json()
    e = make_exam(c, "Đề mở", folder_id=f["id"])
    c.put(f"/api/exams/{e['id']}/published", json={"published": True})
    assert c.post("/api/users", json={"username": "hoc-vien", "password": "matkhau-hoc-vien", "role": "student"}).status_code == 201
    s = TestClient(c.app_ref)
    s.post("/api/auth/login", json={"username": "hoc-vien", "password": "matkhau-hoc-vien"})
    assert [x["folder"] for x in s.get("/api/exams").json()] == [["Thi thử"]]
    assert s.get("/api/folders").status_code == 403


def test_move_many(client):
    c = client
    src = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
    c.post("/api/import/commit", json={"source": src, "status": "approved"})
    f = c.post("/api/folders", json={"kind": "de", "mon": "Toán", "name": "Đợt 1"}).json()
    en = c.post("/api/folders", json={"kind": "de", "mon": "Tiếng Anh", "name": "IELTS"}).json()
    ids = [make_exam(c, f"Đề {i}")["id"] for i in range(3)]
    r = c.put("/api/folders/items", json={"kind": "de", "ids": ids[:2], "folder_id": f["id"]})
    assert r.status_code == 200 and r.json()["moved"] == 2
    got = {e["id"]: e["folder_id"] for e in c.get("/api/exams").json()}
    assert got == {ids[0]: f["id"], ids[1]: f["id"], ids[2]: None}
    assert c.put("/api/folders/items", json={"kind": "de", "ids": ids, "folder_id": en["id"]}).status_code == 422
    assert c.put("/api/folders/items", json={"kind": "de", "ids": [999], "folder_id": None}).status_code == 422
    assert {e["id"]: e["folder_id"] for e in c.get("/api/exams").json()} == got  # lỗi thì không chuyển mục nào
    assert c.put("/api/folders/items", json={"kind": "de", "ids": ids, "folder_id": None}).json()["moved"] == 3


def test_publish_many(client):
    c = client
    src = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
    c.post("/api/import/commit", json={"source": src, "status": "approved"})
    a, b = make_exam(c, "A")["id"], make_exam(c, "B")["id"]
    r = c.post("/api/exams/publish-many", json={"ids": [a, b], "published": True})
    assert r.status_code == 200, r.text
    assert all(e["published"] for e in c.get("/api/exams").json())
    assert c.post("/api/exams/publish-many", json={"ids": [a, 999999], "published": False}).status_code == 404
    assert c.get(f"/api/exams/{a}").json()["published"] is True
    c.post("/api/exams/publish-many", json={"ids": [a], "published": False})
    assert {e["id"]: e["published"] for e in c.get("/api/exams").json()} == {a: False, b: True}


def test_pick_counts(client):
    c = client
    src = (EXAMPLES / "vecto-khong-gian.tex").read_text(encoding="utf-8")
    c.post("/api/import/commit", json={"source": src, "status": "approved"})
    r = c.get("/api/exams/pick-counts", params={"type": "mcq"})
    assert r.status_code == 200, r.text
    data = r.json()
    topic = data["lop-12/vecto-trong-khong-gian"]
    assert topic["all"] == sum(topic[l] for l in ("NB", "TH", "VD", "VDC")) > 0
    avail = c.post("/api/exams/availability", json={"sections": [
        {"name": "I", "type": "mcq", "pick": [{"tag": "lop-12/vecto-trong-khong-gian", "level": "TH", "count": 1}]}]}).json()
    assert avail["sections"][0]["rows"][0] == topic["TH"]
