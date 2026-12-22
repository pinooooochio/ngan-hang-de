"""Nhập lịch dạy từ file sao lưu ứng dụng giảng dạy cũ (modules + sessions)."""

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from helpers import login_admin
from nganhangde import classes
from nganhangde.api import create_app

DATA = {
    "modules": [
        {"id": "111", "name": "Dạy CNN", "rate": 750000, "color": "bg-yellow-500"},
        {"id": "222", "name": "TP EDU", "rate": 500000, "color": "bg-fuchsia-500"},
        {"id": "333", "name": "Lớp trống", "rate": 100000, "color": "bg-green-500"},
    ],
    "sessions": {
        "111-2026-11-02": 1, "111-2026-11-03": 0, "111-2026-11-05": 1, "111-2026-12-01": 1,
        "222-2026-11-01": 2, "222-2026-11-04": 1, "222-2026-12-02": 1,
        "999-2026-11-01": 1, "hỏng": 1,
    },
    "lessonData": {"111-2026-11-02-1": {"content": "bỏ qua"}},
    "paymentRanges": [{"id": "1", "moduleId": "111", "startDate": "2026-11-01", "endDate": "2026-11-30"}],
    "version": "2.1",
}


class FakeDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 22, 12, 0)


@pytest.fixture
def client(db_url, tmp_path, monkeypatch):
    monkeypatch.setenv("NHD_FILES", str(tmp_path / "files"))
    monkeypatch.setattr(classes, "today", lambda: date(2026, 12, 22))
    monkeypatch.setattr(classes, "datetime", FakeDateTime)
    app = create_app(db_url)
    with TestClient(app) as c:
        login_admin(c)
        yield c
    app.state.engine.dispose()


def test_preview_and_import(client):
    c = client
    r = c.post("/api/classes/import-legacy", json={"data": DATA, "mark_paid": True, "dry_run": True})
    assert r.status_code == 200, r.text
    p = {x["name"]: x for x in r.json()["classes"]}
    assert set(p) == {"Dạy CNN", "TP EDU"}  # lớp không có buổi bị bỏ
    assert p["Dạy CNN"]["sessions"] == 3 and p["Dạy CNN"]["off_days"] == 1 and p["Dạy CNN"]["amount"] == 2250000
    assert p["Dạy CNN"]["paid_sessions"] == 2
    assert p["TP EDU"]["sessions"] == 4 and p["TP EDU"]["amount"] == 2000000
    w = " ".join(r.json()["warnings"])
    assert "#999" in w and "hỏng" in w and "Lớp trống" in w
    assert c.get("/api/classes").json() == []  # xem trước không ghi gì

    r = c.post("/api/classes/import-legacy", json={"data": DATA, "mark_paid": True, "dry_run": False})
    assert r.status_code == 200, r.text
    made = {x["name"]: x for x in r.json()["created"]}
    assert made["Dạy CNN"]["invoices"] == 1 and made["TP EDU"]["invoices"] == 0
    cnn, tp = made["Dạy CNN"]["id"], made["TP EDU"]["id"]

    rows = c.get("/api/class-calendar", params={"start": "2026-11-01", "end": "2026-12-31", "class_id": tp}).json()
    assert [r["day"] for r in rows if not r["cancelled"]].count("2026-11-01") == 2
    rows = c.get("/api/class-calendar", params={"start": "2026-11-01", "end": "2026-12-31", "class_id": cnn}).json()
    assert [r["day"] for r in rows if r["cancelled"]] == ["2026-11-03"]

    # Lớp đã thu tháng 11: chỉ còn buổi 01/12 chưa thu; lớp kia còn đủ 4 buổi
    q = c.post("/api/billing/preview", json={"class_id": cnn, "mode": "all"}).json()
    assert q["total"] == 750000 and q["rows"][0]["billed"] == 2
    q = c.post("/api/billing/preview", json={"class_id": tp, "mode": "all"}).json()
    assert q["rows"][0]["n"] == 4 and q["total"] == 2000000

    # nhập lại không tạo trùng
    r = c.post("/api/classes/import-legacy", json={"data": DATA, "dry_run": True}).json()
    assert all(x["exists"] for x in r["classes"])
    r = c.post("/api/classes/import-legacy", json={"data": DATA, "dry_run": False}).json()
    assert r["created"] == [] and len(c.get("/api/classes").json()) == 2


def test_bad_file(client):
    r = client.post("/api/classes/import-legacy", json={"data": {"foo": 1}, "dry_run": True})
    assert r.status_code == 422
