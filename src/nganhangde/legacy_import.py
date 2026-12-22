"""Nhập lịch dạy từ file sao lưu của ứng dụng "giảng dạy" cũ (JSON, phiên bản 2.x).

Chỉ dùng hai phần:
- `modules`: mỗi mục là một lớp (`name`, `rate` = giá mỗi buổi, `color` là tên màu Tailwind).
- `sessions`: khoá `<id lớp>-<YYYY-MM-DD>`, giá trị là số buổi dạy trong ngày (0 = ngày đánh dấu nghỉ).

Mỗi lớp nhập vào có một học viên đại diện cùng tên lớp, là người trả học phí, để trang Thu tiền tính được
số buổi × giá. Tuỳ chọn `paymentRanges` (khoảng ngày đã thu ở ứng dụng cũ) tạo phiếu thu đã thu đủ cho các buổi
trong khoảng đó.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import billing, classes
from .models import ClassMember, ClassRoom, ClassSession, Student

MARK = "[giang-day:{}]"
KEY_RE = re.compile(r"^(\d+)-(\d{4}-\d{2}-\d{2})$")
SLOTS = [("18:00", "19:30"), ("19:45", "21:15"), ("21:15", "22:45"), ("08:00", "09:30")]
TAILWIND = {
    "red": "#ef4444", "orange": "#f97316", "amber": "#f59e0b", "yellow": "#eab308", "lime": "#84cc16",
    "green": "#22c55e", "emerald": "#10b981", "teal": "#14b8a6", "cyan": "#06b6d4", "sky": "#0ea5e9",
    "blue": "#3b82f6", "indigo": "#6366f1", "violet": "#8b5cf6", "purple": "#a855f7", "fuchsia": "#d946ef",
    "pink": "#ec4899", "rose": "#f43f5e", "gray": "#6b7280", "slate": "#64748b",
}


class ImportError_(ValueError):
    pass


def color_of(name: str | None) -> str:
    m = re.match(r"bg-([a-z]+)-\d+", name or "")
    return TAILWIND.get(m.group(1), "#1f5fbf") if m else "#1f5fbf"


@dataclass
class ClassPlan:
    legacy_id: str
    name: str
    rate: int
    color: str
    days: dict[date, int] = field(default_factory=dict)  # ngày -> số buổi
    paid_ranges: list[tuple[date, date]] = field(default_factory=list)
    exists: bool = False

    @property
    def n_sessions(self) -> int:
        return sum(self.days.values())

    @property
    def n_off(self) -> int:
        return sum(1 for v in self.days.values() if v == 0)

    def to_json(self, mark_paid: bool) -> dict:
        days = sorted(self.days)
        paid = 0
        if mark_paid:
            paid = sum(n for d, n in self.days.items() if any(a <= d <= b for a, b in self.paid_ranges))
        return {
            "legacy_id": self.legacy_id, "name": self.name, "rate": self.rate, "color": self.color,
            "sessions": self.n_sessions, "off_days": self.n_off,
            "first": days[0].isoformat() if days else None, "last": days[-1].isoformat() if days else None,
            "amount": self.n_sessions * self.rate, "paid_sessions": paid, "paid_amount": paid * self.rate,
            "exists": self.exists,
        }


def parse(session: Session, data: dict) -> tuple[list[ClassPlan], list[str]]:
    if not isinstance(data, dict) or not isinstance(data.get("modules"), list) or not isinstance(data.get("sessions"), dict):
        raise ImportError_("file không đúng định dạng sao lưu giảng dạy (thiếu modules / sessions)")
    warnings: list[str] = []
    plans: dict[str, ClassPlan] = {}
    for m in data["modules"]:
        try:
            lid, name, rate = str(m["id"]), str(m["name"]).strip(), int(m.get("rate") or 0)
        except (KeyError, TypeError, ValueError):
            warnings.append(f"bỏ qua một lớp không đọc được: {m!r}"[:200])
            continue
        if rate <= 0:
            warnings.append(f"lớp {name} không có giá, nhập với giá 0đ")
        plans[lid] = ClassPlan(lid, name or f"Lớp {lid}", max(rate, 0), color_of(m.get("color")))
    orphans: dict[str, int] = {}
    for key, val in data["sessions"].items():
        mt = KEY_RE.match(str(key))
        try:
            n = int(val)
            day = date.fromisoformat(mt.group(2)) if mt else None
        except (TypeError, ValueError):
            day = None
        if day is None or n < 0:
            warnings.append(f"bỏ qua buổi không đọc được: {key} = {val!r}")
            continue
        plan = plans.get(mt.group(1))
        if plan is None:
            orphans[mt.group(1)] = orphans.get(mt.group(1), 0) + 1
            continue
        plan.days[day] = n
    for lid, n in orphans.items():
        warnings.append(f"{n} ngày thuộc lớp #{lid} không có trong danh sách lớp, bỏ qua")
    for r in data.get("paymentRanges") or []:
        plan = plans.get(str(r.get("moduleId")))
        try:
            a, b = date.fromisoformat(r["startDate"]), date.fromisoformat(r["endDate"])
        except (KeyError, TypeError, ValueError):
            continue
        if plan is not None:
            plan.paid_ranges.append((a, b))
    for p in plans.values():
        p.exists = session.scalar(select(ClassRoom.id).where(ClassRoom.note.contains(MARK.format(p.legacy_id)))) is not None
    out = [p for p in plans.values() if p.days]
    for p in plans.values():
        if not p.days:
            warnings.append(f"lớp {p.name} chưa có buổi nào, bỏ qua")
    return out, warnings


def preview(session: Session, data: dict, mark_paid: bool) -> dict:
    plans, warnings = parse(session, data)
    return {"classes": [p.to_json(mark_paid) for p in plans], "warnings": warnings}


def run(session: Session, data: dict, mark_paid: bool, username: str | None) -> dict:
    plans, warnings = parse(session, data)
    made = []
    for p in plans:
        if p.exists:
            warnings.append(f"lớp {p.name} đã nhập trước đó, bỏ qua")
            continue
        first = min(p.days)
        cls = ClassRoom(name=p.name, color=p.color, schedule=[], start_date=first, fee_mode="buoi",
                        absent_charge=True, note=f"Nhập từ ứng dụng giảng dạy cũ {MARK.format(p.legacy_id)}")
        session.add(cls)
        session.flush()
        classes.set_price(session, cls, p.rate, first)
        st = Student(name=p.name, note="Người trả học phí của lớp (nhập từ ứng dụng giảng dạy cũ)")
        session.add(st)
        session.flush()
        session.add(ClassMember(class_id=cls.id, student_id=st.id, joined=first))
        for d in sorted(p.days):
            n = p.days[d]
            if n == 0:
                a, b = SLOTS[0]
                session.add(ClassSession(class_id=cls.id, day=d, time_start=a, time_end=b, cancelled=True,
                                         cancel_reason="Nghỉ (ứng dụng cũ)", updated_by=username))
            for i in range(n):
                a, b = SLOTS[min(i, len(SLOTS) - 1)]
                session.add(ClassSession(class_id=cls.id, day=d, time_start=a, time_end=b, updated_by=username))
        session.flush()
        n_inv = 0
        if mark_paid:
            for a, b in sorted(p.paid_ranges):
                try:
                    rows, _ = billing.compute(session, cls, "range", a, b)
                    invs = billing.create_invoices(session, cls, rows, None, {}, "Đã thu ở ứng dụng cũ", username)
                except billing.BillingError:
                    continue  # khoảng không có buổi nào chưa thu
                session.flush()
                for inv in invs:
                    if inv.amount > 0:
                        billing.add_payment(session, inv, inv.amount, b, "", "Nhập từ ứng dụng cũ", username)
                    n_inv += 1
            session.flush()
        made.append({"id": cls.id, "name": cls.name, "sessions": p.n_sessions, "invoices": n_inv})
    return {"created": made, "warnings": warnings}
