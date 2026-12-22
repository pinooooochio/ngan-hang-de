"""Thu tiền lớp học: chọn buổi 3 cách, tính theo điểm danh, không thu trùng, không thu trước, giá theo ngày,
trọn gói tháng, ghi nhận thu, tin nhắn, quyền."""

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde import classes
from nganhangde.api import create_app


class FakeDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 22, 12, 0)


@pytest.fixture
def client(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    # hôm nay là 22/12/2026 lúc 12:00 (buổi 18:00 hôm nay chưa dạy)
    monkeypatch.setattr(classes, "today", lambda: date(2026, 12, 22))
    monkeypatch.setattr(classes, "datetime", FakeDateTime)
    app = create_app(db_url)
    with TestClient(app) as c:
        login_admin(c)
        c.app_ref = app
        yield c
    app.state.engine.dispose()


def setup_class(c, **kw):
    body = {"name": "Toán 12A", "schedule": [{"wd": 1, "start": "18:00", "end": "19:30"},
                                            {"wd": 3, "start": "18:00", "end": "19:30"}],
            "start_date": "2026-12-01", "price": 200000, **kw}
    cls = c.post("/api/classes", json=body).json()
    for name in ("An", "Bình", "Chi"):
        r = c.post(f"/api/classes/{cls['id']}/members", json={"student": {"name": name}, "joined": "2026-12-01"})
        assert r.status_code == 201, r.text
    members = {m["student"]["name"]: m["student"]["id"] for m in r.json()["members"]}
    rows = c.get("/api/class-calendar", params={"start": "2026-12-01", "end": "2026-12-31"}).json()
    return cls, members, {r["day"]: r["id"] for r in rows}


def preview(c, cls, **kw):
    r = c.post("/api/billing/preview", json={"class_id": cls["id"], **kw})
    assert r.status_code == 200, r.text
    return {x["name"]: x for x in r.json()["rows"]}, r.json()


def test_billing_rules_and_no_double(client):
    c = client
    cls, st, days = setup_class(c)
    # tháng 12 đến hôm nay: 01, 03, 08, 10, 15, 17 đã dạy; 22 (18:00) chưa tới giờ -> không thu trước
    c.put(f"/api/class-sessions/{days['2026-12-10']}", json={"cancelled": True})
    c.put(f"/api/class-sessions/{days['2026-12-03']}/attendance", json={"items": {str(st["An"]): "phep", str(st["Bình"]): "vang"}})
    rows, data = preview(c, cls)
    assert data["n_chosen"] == 5
    assert rows["An"]["n"] == 4 and rows["An"]["phep"] == 1
    assert rows["Bình"]["n"] == 5 and rows["Bình"]["vang"] == 1  # vắng không phép vẫn tính
    assert rows["Chi"]["amount"] == 5 * 200000
    assert data["total"] == 14 * 200000

    # lớp không tính vắng không phép
    c.put(f"/api/classes/{cls['id']}", json={"absent_charge": False})
    rows, _ = preview(c, cls)
    assert rows["Bình"]["n"] == 4 and rows["Bình"]["vang_free"] == 1
    c.put(f"/api/classes/{cls['id']}", json={"absent_charge": True})

    # thu từ ngày 01 đến 08, giảm trừ cho Chi
    r = c.post("/api/invoices", json={"class_id": cls["id"], "mode": "range", "start": "2026-12-01", "end": "2026-12-08",
                                      "discounts": {str(st["Chi"]): 50000}})
    assert r.status_code == 201, r.text
    invs = {x["student_name"]: x for x in r.json()}
    assert invs["An"]["amount"] == 400000 and invs["An"]["n_items"] == 2
    assert invs["Chi"]["total"] == 550000 and invs["Chi"]["status"] == "chua-thu"
    assert invs["Chi"]["from_date"] == "2026-12-01" and invs["Chi"]["to_date"] == "2026-12-08"

    # "tất cả buổi chưa thu" giờ chỉ còn 15, 17
    rows, _ = preview(c, cls)
    assert rows["Chi"]["n"] == 2 and rows["Chi"]["billed"] == 3
    # thu lại khoảng cũ: không còn gì
    r = c.post("/api/invoices", json={"class_id": cls["id"], "mode": "range", "start": "2026-12-01", "end": "2026-12-08"})
    assert r.status_code == 422
    # chọn từng buổi
    rows, _ = preview(c, cls, mode="pick", session_ids=[days["2026-12-15"]])
    assert rows["An"]["n"] == 1 and rows["An"]["days"] == ["2026-12-15"]
    r = c.post("/api/invoices", json={"class_id": cls["id"], "mode": "pick", "session_ids": [days["2026-12-15"]],
                                      "students": [st["An"]]})
    assert [x["student_name"] for x in r.json()] == ["An"]

    # buổi đã thu: không báo nghỉ, không xoá được; lịch cho Admin biết ai đã thu
    assert c.put(f"/api/class-sessions/{days['2026-12-01']}", json={"cancelled": True}).status_code == 422
    assert set(c.get(f"/api/class-sessions/{days['2026-12-01']}").json()["billed"]) == set(st.values())

    opts = c.get("/api/billing/options", params={"class_id": cls["id"]}).json()
    assert [(o["day"], o["unbilled"]) for o in opts["sessions"]] == [
        ("2026-12-01", 0), ("2026-12-03", 0), ("2026-12-08", 0), ("2026-12-15", 2), ("2026-12-17", 3)]


def test_payments_message_and_delete(client):
    c = client
    cls, st, days = setup_class(c)
    inv = c.post("/api/invoices", json={"class_id": cls["id"], "mode": "range", "start": "2026-12-01",
                                        "end": "2026-12-03", "students": [st["An"]]}).json()[0]
    assert inv["code"] == f"PT-{inv['id']:04d}"
    r = c.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 100000, "paid_on": "2026-12-20", "method": "Chuyển khoản"})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "mot-phan" and d["left"] == 300000
    assert "2 buổi × 200.000đ = 400.000đ" in d["message"] and "Các buổi: 01/12, 03/12." in d["message"]
    assert "Còn lại: 300.000đ" in d["message"]
    assert c.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 400000, "paid_on": "2026-12-21"}).status_code == 422
    d = c.post(f"/api/invoices/{inv['id']}/payments", json={"amount": 300000, "paid_on": "2026-12-21"}).json()
    assert d["status"] == "da-thu" and len(d["payments"]) == 2
    assert [x["status"] for x in c.get("/api/invoices", params={"status": "da-thu"}).json()] == ["da-thu"]

    # phiếu đã thu tiền không xoá được; xoá các lần thu rồi xoá phiếu thì buổi trở lại "chưa thu"
    assert c.delete(f"/api/invoices/{inv['id']}").status_code == 422
    for p in d["payments"]:
        assert c.delete(f"/api/payments/{p['id']}").status_code == 200
    assert c.delete(f"/api/invoices/{inv['id']}").status_code == 200
    rows, _ = preview(c, cls)
    assert rows["An"]["billed"] == 0
    # lớp có phiếu thu thì không xoá được
    c.post("/api/invoices", json={"class_id": cls["id"]})
    assert c.delete(f"/api/classes/{cls['id']}").status_code == 422


def test_price_change_and_monthly(client):
    c = client
    cls, st, days = setup_class(c)
    c.post(f"/api/classes/{cls['id']}/prices", json={"price": 250000, "from_date": "2026-12-15"})
    rows, data = preview(c, cls)
    # 01, 03, 08, 10 giá cũ; 15, 17 giá mới
    assert rows["An"]["amount"] == 4 * 200000 + 2 * 250000
    inv = c.post("/api/invoices", json={"class_id": cls["id"], "students": [st["An"]]}).json()[0]
    msg = c.get(f"/api/invoices/{inv['id']}").json()["message"]
    assert "4 buổi × 200.000đ + 2 buổi × 250.000đ" in msg

    # lớp trọn gói tháng
    m = c.post("/api/classes", json={"name": "Anh 10", "fee_mode": "thang", "price": 1200000, "start_date": "2026-11-01",
                                     "schedule": [{"wd": 4, "start": "19:00", "end": "20:30"}]}).json()
    c.post(f"/api/classes/{m['id']}/members", json={"student": {"name": "Dung"}, "joined": "2026-11-01"})
    c.post(f"/api/classes/{m['id']}/members", json={"student": {"name": "Em"}, "joined": "2026-12-01"})
    rows, data = preview(c, m)
    assert data["n_chosen"] == 2  # tháng 11, 12 đã có buổi dạy; tháng 1 chưa
    assert rows["Dung"]["days"] == ["2026-11", "2026-12"] and rows["Dung"]["amount"] == 2400000
    assert rows["Em"]["days"] == ["2026-12"]
    inv = c.post("/api/invoices", json={"class_id": m["id"], "mode": "pick", "months": ["2026-11"]}).json()
    assert [(x["student_name"], x["from_date"], x["to_date"]) for x in inv] == [("Dung", "2026-11-01", "2026-11-30")]
    assert "tháng 11/2026" in c.get(f"/api/invoices/{inv[0]['id']}").json()["message"]
    rows, _ = preview(c, m)
    assert rows["Dung"]["days"] == ["2026-12"] and rows["Dung"]["billed"] == 1


def test_editor_cannot_see_money(client):
    c = client
    cls, st, days = setup_class(c)
    c.post("/api/users", json={"username": "soande", "password": "matkhau-1234", "role": "editor"})
    with TestClient(c.app_ref) as e:
        e.post("/api/auth/login", json={"username": "soande", "password": "matkhau-1234"})
        assert e.post("/api/billing/preview", json={"class_id": cls["id"]}).status_code == 403
        assert e.get("/api/invoices").status_code == 403
        assert e.post("/api/invoices", json={"class_id": cls["id"]}).status_code == 403
        assert e.get(f"/api/class-sessions/{days['2026-12-01']}").json()["billed"] == []


def test_stats_and_export(client):
    c = client
    cls, st, days = setup_class(c)
    # 6 buổi đã dạy × 3 học viên × 200k = 3.600.000 phát sinh trong tháng 12
    inv = c.post("/api/invoices", json={"class_id": cls["id"], "mode": "range", "start": "2026-12-01",
                                        "end": "2026-12-08", "discounts": {str(st["An"]): 100000}}).json()
    an = next(x for x in inv if x["student_name"] == "An")
    c.post(f"/api/invoices/{an['id']}/payments", json={"amount": 500000, "paid_on": "2026-12-20", "method": "Tiền mặt"})
    s = c.get("/api/billing/stats", params={"start": "2026-12-01", "end": "2026-12-31"}).json()
    assert s["incurred"] == 3600000
    assert s["paid"] == 500000
    assert s["owe"] == 1200000
    assert s["unbilled"] == 3 * 3 * 200000  # 10, 15, 17
    assert s["taught"] == 6
    assert [m["month"] for m in s["months"]] == ["2026-12"] and s["months"][0]["discount"] == 100000
    row = s["classes"][0]
    assert row["incurred"] == 3600000 and row["invoiced"] == 1700000 and row["paid"] == 500000
    # An đóng 500k / 500k phải thu (600k - giảm 100k): hết nợ
    assert {d["student_name"]: d["left"] for d in s["debts"]} == {"Bình": 600000, "Chi": 600000}

    # tháng 11: chưa có gì
    s = c.get("/api/billing/stats", params={"start": "2026-11-01", "end": "2026-11-30"}).json()
    assert s["incurred"] == 0 and s["paid"] == 0 and s["owe"] == 1200000  # còn nợ tính đến hôm nay

    r = c.get("/api/billing/export.csv", params={"start": "2026-12-01", "end": "2026-12-31"})
    assert r.status_code == 200 and r.text.startswith("\ufeffNgày thu,")
    assert "20/12/2026" in r.text and "500000" in r.text and "An" in r.text
    r = c.get("/api/billing/export.csv", params={"start": "2026-12-01", "end": "2026-12-31", "kind": "phieu"})
    lines = r.text.strip().splitlines()
    assert len(lines) == 4 and "Đã thu" in r.text and "Chưa thu" in r.text
