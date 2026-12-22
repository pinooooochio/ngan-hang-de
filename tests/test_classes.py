"""Lớp học: lịch cố định tự sinh buổi, đổi lịch, học bù, báo nghỉ, dời buổi, học viên, điểm danh, quyền, sao lưu."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde import backup, classes
from nganhangde.api import create_app


@pytest.fixture
def client(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    monkeypatch.setenv("NHD_BACKUPS", str(tmp_path / "backups"))
    # cố định "hôm nay" để lịch không đổi theo ngày chạy test
    monkeypatch.setattr(classes, "today", lambda: date(2026, 12, 22))
    app = create_app(db_url)
    with TestClient(app) as c:
        login_admin(c)
        c.app_ref = app
        yield c
    app.state.engine.dispose()


def make_class(c, **kw):
    body = {"name": "Toán 12A", "mon": "Toán", "color": "#1f5fbf",
            # thứ 3, thứ 5 lúc 18:00
            "schedule": [{"wd": 1, "start": "18:00", "end": "19:30"}, {"wd": 3, "start": "18:00", "end": "19:30"}],
            "start_date": "2026-12-01", "price": 200000, **kw}
    r = c.post("/api/classes", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def calendar(c, start, end, **kw):
    r = c.get("/api/class-calendar", params={"start": start, "end": end, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_schedule_generates_sessions(client):
    c = client
    cls = make_class(c)
    assert cls["schedule_text"] == "Thứ 3 18:00–19:30, Thứ 5 18:00–19:30"
    assert cls["price"] == 200000
    rows = calendar(c, "2026-12-01", "2026-12-31")
    days = [r["day"] for r in rows]
    assert days == ["2026-12-01", "2026-12-03", "2026-12-08", "2026-12-10", "2026-12-15", "2026-12-17",
                    "2026-12-22", "2026-12-24", "2026-12-29", "2026-12-31"]
    # xem lại không sinh trùng
    assert len(calendar(c, "2026-11-01", "2026-12-31")) == 10
    # lớp có ngày kết thúc
    short = make_class(c, name="Lớp ngắn", end_date="2026-12-10")
    rows = calendar(c, "2026-12-01", "2027-01-31", class_id=short["id"])
    assert [r["day"] for r in rows] == ["2026-12-01", "2026-12-03", "2026-12-08", "2026-12-10"]

    bad = c.post("/api/classes", json={"name": "x", "start_date": "2026-12-01",
                                       "schedule": [{"wd": 1, "start": "19:00", "end": "18:00"}]})
    assert bad.status_code == 422


def test_reschedule_keeps_touched_sessions(client):
    c = client
    cls = make_class(c)
    rows = calendar(c, "2026-12-01", "2027-01-31")
    by_day = {r["day"]: r for r in rows}
    # buổi 29/12 có ghi nội dung, buổi 05/01 được dời sang 06/01
    assert c.put(f"/api/class-sessions/{by_day['2026-12-29']['id']}", json={"note": "Tích phân"}).status_code == 200
    r = c.put(f"/api/class-sessions/{by_day['2027-01-05']['id']}", json={"day": "2027-01-06"})
    assert r.json()["moved"] is True
    # đổi lịch từ 25/12: chỉ còn thứ 7
    r = c.put(f"/api/classes/{cls['id']}", json={"schedule": [{"wd": 5, "start": "08:00", "end": "09:30"}],
                                                 "apply_from": "2026-12-25"})
    assert r.status_code == 200, r.text
    rows = calendar(c, "2026-12-01", "2027-01-15")
    got = [(r["day"], r["time_start"]) for r in rows]
    # trước 25/12 giữ nguyên; sau đó: buổi có ghi chú và buổi đã dời giữ lại, thêm các thứ 7
    assert ("2026-12-24", "18:00") in got and ("2026-12-22", "18:00") in got
    assert ("2026-12-29", "18:00") in got and ("2027-01-06", "18:00") in got
    assert ("2026-12-31", "18:00") not in got and ("2027-01-07", "18:00") not in got
    assert ("2026-12-26", "08:00") in got and ("2027-01-02", "08:00") in got and ("2027-01-09", "08:00") in got
    # buổi đã dời không bị sinh lại ở ngày cũ
    assert ("2027-01-05", "18:00") not in got


def test_cancel_makeup_and_attendance(client):
    c = client
    cls = make_class(c)
    a = c.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": "Nguyễn Minh Anh", "parent_phone": "0901"},
                                                          "joined": "2026-12-01"})
    assert a.status_code == 201, a.text
    b = c.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": "Trần Gia Bảo"}, "joined": "2026-12-10"}).json()
    assert [m["student"]["name"] for m in b["members"]] == ["Nguyễn Minh Anh", "Trần Gia Bảo"]
    anh, bao = (m["student"]["id"] for m in b["members"])

    rows = {r["day"]: r for r in calendar(c, "2026-12-01", "2026-12-31")}
    s1 = c.get(f"/api/class-sessions/{rows['2026-12-01']['id']}").json()
    assert [x["name"] for x in s1["attendance"]] == ["Nguyễn Minh Anh"]  # Bảo vào lớp từ 10/12
    s = c.get(f"/api/class-sessions/{rows['2026-12-15']['id']}").json()
    assert s["past"] and len(s["attendance"]) == 2 and all(x["status"] is None for x in s["attendance"])

    r = c.put(f"/api/class-sessions/{s['id']}/attendance", json={"items": {str(anh): "phep", str(bao): "vang"}})
    assert r.status_code == 200, r.text
    assert {x["name"]: x["status"] for x in r.json()["attendance"]} == {"Nguyễn Minh Anh": "phep", "Trần Gia Bảo": "vang"}
    r = c.put(f"/api/class-sessions/{s['id']}/attendance", json={"items": {str(anh): None}})
    assert {x["name"]: x["status"] for x in r.json()["attendance"]} == {"Nguyễn Minh Anh": None, "Trần Gia Bảo": "vang"}
    assert calendar(c, "2026-12-15", "2026-12-15")[0]["absent"] == {"phep": 0, "vang": 1}
    # học viên chưa vào lớp không điểm danh được
    r = c.put(f"/api/class-sessions/{rows['2026-12-01']['id']}/attendance", json={"items": {str(bao): "co"}})
    assert r.status_code == 422

    # báo nghỉ rồi thêm buổi học bù
    r = c.put(f"/api/class-sessions/{rows['2026-12-17']['id']}", json={"cancelled": True, "cancel_reason": "Thầy bận"})
    assert r.json()["cancelled"] and r.json()["cancel_reason"] == "Thầy bận"
    assert c.put(f"/api/class-sessions/{rows['2026-12-17']['id']}/attendance", json={"items": {}}).status_code == 422
    bu = c.post(f"/api/classes/{cls['id']}/sessions", json={"day": "2026-12-20", "time_start": "08:00",
                                                           "time_end": "09:30", "note": "Học bù"})
    assert bu.status_code == 201 and bu.json()["extra"]
    # buổi theo lịch không xoá được, buổi bù thì được
    assert c.delete(f"/api/class-sessions/{rows['2026-12-17']['id']}").status_code == 422
    assert c.delete(f"/api/class-sessions/{bu.json()['id']}").status_code == 200

    # học viên có điểm danh: không xoá khỏi lớp, chỉ đặt ngày nghỉ học
    mem = {m["student"]["name"]: m["id"] for m in b["members"]}
    assert c.delete(f"/api/classes/{cls['id']}/members/{mem['Trần Gia Bảo']}").status_code == 422
    r = c.put(f"/api/classes/{cls['id']}/members/{mem['Trần Gia Bảo']}", json={"left_on": "2026-12-20"})
    assert r.status_code == 200
    s = c.get(f"/api/class-sessions/{rows['2026-12-22']['id']}").json()
    assert [x["name"] for x in s["attendance"]] == ["Nguyễn Minh Anh"]


def test_price_history(client):
    c = client
    cls = make_class(c)
    r = c.post(f"/api/classes/{cls['id']}/prices", json={"price": 250000, "from_date": "2027-01-01"})
    assert [p["price"] for p in r.json()["prices"]] == [200000, 250000]
    assert r.json()["price"] == 200000  # hôm nay (22/12) vẫn giá cũ
    from sqlalchemy.orm import Session

    with Session(c.app_ref.state.engine) as s:
        rows = classes.prices(s, cls["id"])
        assert classes.price_on(rows, date(2026, 12, 31)) == 200000
        assert classes.price_on(rows, date(2027, 1, 1)) == 250000
        assert classes.price_on(rows, date(2026, 11, 1)) == 200000


def test_editor_rights_and_backup(client, tmp_path):
    c = client
    cls = make_class(c)
    c.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": "Lê Thu Hà", "parent_phone": "0909"},
                                                          "joined": "2026-12-01"})
    sid = calendar(c, "2026-12-01", "2026-12-31")[0]["id"]
    assert c.post("/api/users", json={"username": "soande", "password": "matkhau-1234", "role": "editor"}).status_code == 201

    app = c.app_ref
    with TestClient(app) as e:
        assert e.post("/api/auth/login", json={"username": "soande", "password": "matkhau-1234"}).status_code == 200
        lst = e.get("/api/classes").json()
        assert lst[0]["name"] == "Toán 12A" and "price" not in lst[0]  # Soạn đề không thấy học phí
        detail = e.get(f"/api/classes/{cls['id']}").json()
        assert "parent_phone" not in detail["members"][0]["student"]
        assert e.put(f"/api/class-sessions/{sid}", json={"note": "Ôn tập"}).status_code == 200
        assert e.get(f"/api/class-sessions/{sid}").json()["updated_by"] == "soande"
        assert e.post("/api/classes", json={"name": "x", "start_date": "2026-12-01"}).status_code == 403
        assert e.put(f"/api/classes/{cls['id']}", json={"name": "y"}).status_code == 403
        assert e.get("/api/students").status_code == 403

    # sao lưu có dữ liệu lớp học, khôi phục lại đủ
    archive = tmp_path / "b.zip"
    with open(archive, "wb") as f:
        backup.write_backup(app.state.engine, f, include_files=False)
    c.delete(f"/api/classes/{cls['id']}")
    assert c.get("/api/classes").json() == []
    backup.restore(app.state.engine, archive)
    login_admin(c)
    lst = c.get("/api/classes").json()
    assert lst[0]["name"] == "Toán 12A" and lst[0]["price"] == 200000
    s = c.get(f"/api/class-sessions/{sid}").json()
    assert s["note"] == "Ôn tập" and s["attendance"][0]["name"] == "Lê Thu Hà"
