"""Thu tiền học phí lớp học: chọn buổi (tất cả buổi chưa thu, từ ngày A đến ngày B, hoặc từng buổi), tính tiền từng
học viên theo điểm danh, tạo phiếu thu, ghi nhận các lần thu.

Quy tắc (đã chốt với người dùng):
- Chỉ thu buổi đã dạy (đã tới giờ học, không báo nghỉ); không thu trước buổi chưa học.
- Có mặt (hoặc chưa điểm danh) thì tính tiền; nghỉ có phép không tính; vắng không phép tính khi lớp bật `absent_charge`.
- Chỉ tính những buổi học viên đang trong lớp (từ ngày vào tới ngày nghỉ học).
- Giá mỗi buổi là mức học phí áp dụng vào ngày của buổi đó.
- Lớp trọn gói tháng: mỗi tháng một dòng, tính khi tháng đó lớp đã dạy ít nhất một buổi và học viên đang học trong tháng.
- Mỗi buổi / tháng của một học viên chỉ nằm trong một phiếu.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import classes
from .models import ClassRoom, ClassSession, Invoice, InvoiceItem, Payment, Student

METHODS = ["Tiền mặt", "Chuyển khoản"]


class BillingError(Exception):
    pass


@dataclass
class Line:
    day: date
    price: int
    session_id: int | None = None
    month: str | None = None
    status: str | None = None  # điểm danh của buổi (None: chưa điểm danh = có mặt)


@dataclass
class Row:
    student: Student
    lines: list[Line] = field(default_factory=list)  # dòng sẽ thu
    phep: list[date] = field(default_factory=list)  # nghỉ có phép, không tính
    vang_free: list[date] = field(default_factory=list)  # vắng không phép, lớp không tính
    billed: int = 0  # buổi / tháng trong lựa chọn đã thu ở phiếu trước

    @property
    def amount(self) -> int:
        return sum(x.price for x in self.lines)


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_range(key: str) -> tuple[date, date]:
    y, m = map(int, key.split("-"))
    first = date(y, m, 1)
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def taught_sessions(session: Session, cls: ClassRoom) -> list[ClassSession]:
    """Các buổi đã dạy của lớp (đã tới giờ học, không báo nghỉ), sinh thêm buổi theo lịch tới hôm nay nếu cần."""
    classes.ensure_sessions(session, cls, classes.today())
    rows = session.scalars(select(ClassSession).where(ClassSession.class_id == cls.id,
                                                      ClassSession.cancelled.is_(False),
                                                      ClassSession.day <= classes.today())
                           .order_by(ClassSession.day, ClassSession.time_start))
    return [s for s in rows if classes.is_past(s)]


def billed_keys(session: Session, cls: ClassRoom) -> tuple[set[tuple[int, int]], set[tuple[str, int]]]:
    """(buổi, học viên) và (tháng, học viên) đã nằm trong phiếu thu."""
    by_session, by_month = set(), set()
    for sid, month, st in session.execute(select(InvoiceItem.session_id, InvoiceItem.month, InvoiceItem.student_id)
                                          .where(InvoiceItem.class_id == cls.id)):
        if sid is not None:
            by_session.add((sid, st))
        if month is not None:
            by_month.add((month, st))
    return by_session, by_month


def pick_sessions(taught: list[ClassSession], mode: str, start: date | None, end: date | None,
                  ids: list[int] | None) -> list[ClassSession]:
    if mode == "all":
        return taught
    if mode == "range":
        return [s for s in taught if (start is None or s.day >= start) and (end is None or s.day <= end)]
    if mode == "pick":
        want = set(ids or [])
        return [s for s in taught if s.id in want]
    raise BillingError(f"cách chọn buổi không hợp lệ: {mode}")


def compute(session: Session, cls: ClassRoom, mode: str = "all", start: date | None = None, end: date | None = None,
            session_ids: list[int] | None = None, months: list[str] | None = None) -> tuple[list[Row], list]:
    """Tính tiền từng học viên cho lựa chọn. Trả về (các dòng theo học viên, các buổi / tháng đã chọn)."""
    taught = taught_sessions(session, cls)
    members = classes.members(session, cls.id)
    prices = classes.prices(session, cls.id)
    if not prices:
        raise BillingError("lớp chưa có học phí")
    by_session, by_month = billed_keys(session, cls)
    rows = {st.id: Row(st) for _, st in members}

    if cls.fee_mode == "thang":
        taught_months = sorted({month_key(s.day) for s in taught})
        if mode == "all":
            chosen = taught_months
        elif mode == "range":
            chosen = [m for m in taught_months
                      if (start is None or month_range(m)[1] >= start) and (end is None or month_range(m)[0] <= end)]
        elif mode == "pick":
            chosen = [m for m in taught_months if m in set(months or [])]
        else:
            raise BillingError(f"cách chọn không hợp lệ: {mode}")
        for m in chosen:
            first, last = month_range(m)
            for mem, st in members:
                if mem.joined > last or (mem.left_on is not None and mem.left_on < first):
                    continue
                if (m, st.id) in by_month:
                    rows[st.id].billed += 1
                    continue
                rows[st.id].lines.append(Line(day=first, price=classes.price_on(prices, first) or 0, month=m))
        return list(rows.values()), chosen

    chosen = pick_sessions(taught, mode, start, end, session_ids)
    att = classes.attendance_map(session, [s.id for s in chosen])
    for s in chosen:
        for _, st in classes.members_on(members, s.day):
            r = rows[st.id]
            if (s.id, st.id) in by_session:
                r.billed += 1
                continue
            status = att.get(s.id, {}).get(st.id)
            if status == "phep":
                r.phep.append(s.day)
            elif status == "vang" and not cls.absent_charge:
                r.vang_free.append(s.day)
            else:
                r.lines.append(Line(day=s.day, price=classes.price_on(prices, s.day) or 0, session_id=s.id,
                                    status=status))
    return list(rows.values()), chosen


def create_invoices(session: Session, cls: ClassRoom, rows: list[Row], students: set[int] | None,
                    discounts: dict[int, int], note: str | None, username: str | None) -> list[Invoice]:
    """Tạo mỗi học viên một phiếu cho các dòng chưa thu (bỏ qua học viên không có dòng nào)."""
    out = []
    for r in rows:
        if not r.lines or (students is not None and r.student.id not in students):
            continue
        disc = int(discounts.get(r.student.id, 0) or 0)
        if disc < 0 or disc > r.amount:
            raise BillingError(f"giảm trừ của {r.student.name} phải từ 0 đến {r.amount:,}đ".replace(",", "."))
        days = [x.day if x.month is None else month_range(x.month)[1] for x in r.lines] + [x.day for x in r.lines]
        inv = Invoice(class_id=cls.id, student_id=r.student.id, from_date=min(days), to_date=max(days),
                      amount=r.amount, discount=disc, note=note or None, created_by=username)
        session.add(inv)
        session.flush()
        for x in r.lines:
            session.add(InvoiceItem(invoice_id=inv.id, class_id=cls.id, student_id=r.student.id,
                                    session_id=x.session_id, month=x.month, day=x.day, price=x.price))
        out.append(inv)
    if not out:
        raise BillingError("không có buổi nào cần thu trong lựa chọn này")
    return out


def paid_map(session: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    return dict(session.execute(select(Payment.invoice_id, func.sum(Payment.amount))
                                .where(Payment.invoice_id.in_(ids)).group_by(Payment.invoice_id)).all())


def status(total: int, paid: int) -> str:
    if paid >= total:
        return "da-thu"
    return "mot-phan" if paid > 0 else "chua-thu"


STATUS_NAMES = {"da-thu": "Đã thu", "mot-phan": "Thu một phần", "chua-thu": "Chưa thu"}


def add_payment(session: Session, inv: Invoice, amount: int, paid_on: date, method: str, note: str | None,
                username: str | None) -> Payment:
    if amount <= 0:
        raise BillingError("số tiền thu phải lớn hơn 0")
    left = inv.amount - inv.discount - paid_map(session, [inv.id]).get(inv.id, 0)
    if amount > left:
        raise BillingError(f"phiếu chỉ còn {fmt_money(left)} chưa thu")
    p = Payment(invoice_id=inv.id, amount=amount, paid_on=paid_on, method=method or METHODS[0], note=note or None,
                created_by=username)
    session.add(p)
    return p


def delete_invoice(session: Session, inv: Invoice) -> None:
    if session.scalar(select(Payment.id).where(Payment.invoice_id == inv.id).limit(1)) is not None:
        raise BillingError("phiếu đã có lần thu tiền; hãy xoá các lần thu trước")
    session.execute(delete(InvoiceItem).where(InvoiceItem.invoice_id == inv.id))
    session.delete(inv)


def fmt_money(n: int) -> str:
    return f"{n:,}đ".replace(",", ".")


def fmt_day(d: date) -> str:
    return f"{d.day:02d}/{d.month:02d}"


def message(cls: ClassRoom, student: Student, inv: Invoice, items: list[InvoiceItem], paid: int) -> str:
    """Tin nhắn báo học phí gửi phụ huynh (chép dán qua Zalo, SMS)."""
    total = inv.amount - inv.discount
    lines = [f"Kính gửi phụ huynh em {student.name},"]
    if any(x.month for x in items):
        months = ", ".join(f"{x.month[5:]}/{x.month[:4]}" for x in items)
        lines.append(f"Học phí lớp {cls.name} tháng {months}: {fmt_money(inv.amount)}.")
    else:
        by_price: dict[int, int] = {}
        for x in items:
            by_price[x.price] = by_price.get(x.price, 0) + 1
        parts = " + ".join(f"{n} buổi × {fmt_money(p)}" for p, n in sorted(by_price.items()))
        lines.append(f"Học phí lớp {cls.name} từ {fmt_day(inv.from_date)} đến {fmt_day(inv.to_date)}/{inv.to_date.year}: "
                     f"{parts} = {fmt_money(inv.amount)}.")
        lines.append("Các buổi: " + ", ".join(fmt_day(x.day) for x in items) + ".")
    if inv.discount:
        lines.append(f"Giảm trừ: {fmt_money(inv.discount)}. Cần đóng: {fmt_money(total)}.")
    if paid:
        lines.append(f"Đã thu: {fmt_money(paid)}. Còn lại: {fmt_money(max(0, total - paid))}.")
    lines.append("Cảm ơn phụ huynh.")
    return "\n".join(lines)


# ---------- Thống kê ----------


def stats(session: Session, start: date, end: date) -> dict:
    """Thống kê thu tiền trong khoảng ngày [start, end]:
    - học phí phát sinh: tiền các buổi (tháng) đã dạy có tính tiền, theo ngày của buổi, dù đã lập phiếu hay chưa;
    - đã thu: các lần thu có ngày thu trong khoảng;
    - còn nợ trên phiếu và tiền buổi đã dạy chưa lập phiếu: tính đến hôm nay, không theo khoảng ngày."""
    today = classes.today()
    in_range = lambda d: start <= d <= end  # noqa: E731
    cls_list = list(session.scalars(select(ClassRoom).order_by(ClassRoom.archived, ClassRoom.name)))
    invoices = list(session.scalars(select(Invoice)))
    paid = paid_map(session, [i.id for i in invoices])
    payments = list(session.scalars(select(Payment).where(Payment.paid_on >= start, Payment.paid_on <= end)))
    inv_by_id = {i.id: i for i in invoices}
    names = dict(session.execute(select(Student.id, Student.name)).all())

    months: dict[str, dict] = {}

    def month(key: str) -> dict:
        return months.setdefault(key, {"month": key, "incurred": 0, "paid": 0, "discount": 0})

    d = date(start.year, start.month, 1)
    while d <= end:
        month(month_key(d))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)

    by_class = {}
    for c in cls_list:
        by_class[c.id] = {"id": c.id, "name": c.name, "color": c.color, "archived": c.archived, "fee_mode": c.fee_mode,
                          "n_members": len(classes.members_on(classes.members(session, c.id), today)),
                          "taught": 0, "incurred": 0, "invoiced": 0, "paid": 0, "owe": 0, "unbilled": 0}
    # buổi đã dạy trong khoảng
    for s in session.scalars(select(ClassSession).where(
            ClassSession.cancelled.is_(False), ClassSession.day >= start, ClassSession.day <= min(end, today))):
        if s.class_id in by_class and classes.is_past(s):
            by_class[s.class_id]["taught"] += 1
    # tiền đã lập phiếu (theo ngày buổi) + tiền chưa lập phiếu
    for x in session.scalars(select(InvoiceItem)):
        if in_range(x.day) and x.class_id in by_class:
            by_class[x.class_id]["incurred"] += x.price
            month(month_key(x.day))["incurred"] += x.price
    unbilled_total = 0
    for c in cls_list:
        if not classes.prices(session, c.id):
            continue
        rows, _ = compute(session, c, "all")
        for r in rows:
            for x in r.lines:
                by_class[c.id]["unbilled"] += x.price
                unbilled_total += x.price
                if in_range(x.day):
                    by_class[c.id]["incurred"] += x.price
                    month(month_key(x.day))["incurred"] += x.price
    debts = []
    owe_total = 0
    for i in invoices:
        total = i.amount - i.discount
        left = max(0, total - paid.get(i.id, 0))
        b = by_class.get(i.class_id)
        if b is not None:
            b["owe"] += left
            if in_range(i.to_date):
                b["invoiced"] += total
        if in_range(i.to_date):
            month(month_key(i.to_date))["discount"] += i.discount
        owe_total += left
        if left:
            debts.append({"invoice_id": i.id, "code": f"PT-{i.id:04d}", "student_id": i.student_id,
                          "student_name": names.get(i.student_id), "class_id": i.class_id,
                          "class_name": b["name"] if b else None, "from_date": i.from_date.isoformat(),
                          "to_date": i.to_date.isoformat(), "left": left, "total": total,
                          "days": (today - i.created_at.date()).days})
    paid_total = 0
    for p in payments:
        paid_total += p.amount
        month(month_key(p.paid_on))["paid"] += p.amount
        i = inv_by_id.get(p.invoice_id)
        if i is not None and i.class_id in by_class:
            by_class[i.class_id]["paid"] += p.amount
    debts.sort(key=lambda x: (-x["left"], x["student_name"] or ""))
    return {
        "start": start.isoformat(), "end": end.isoformat(),
        "paid": paid_total, "owe": owe_total, "unbilled": unbilled_total,
        "incurred": sum(m["incurred"] for m in months.values() if start <= month_range(m["month"])[1] and month_range(m["month"])[0] <= end),
        "taught": sum(b["taught"] for b in by_class.values()),
        "months": sorted((m for m in months.values()), key=lambda m: m["month"]),
        "classes": [b for b in by_class.values() if not b["archived"] or any(b[k] for k in ("incurred", "paid", "owe"))],
        "debts": debts,
    }


def payments_csv_rows(session: Session, start: date, end: date) -> list[list]:
    """Sổ thu tiền: mỗi lần thu một dòng."""
    names = dict(session.execute(select(Student.id, Student.name)).all())
    cnames = dict(session.execute(select(ClassRoom.id, ClassRoom.name)).all())
    out = [["Ngày thu", "Mã phiếu", "Học viên", "Lớp", "Kỳ học phí", "Số tiền", "Hình thức", "Ghi chú", "Người ghi"]]
    q = (select(Payment, Invoice).join(Invoice, Invoice.id == Payment.invoice_id)
         .where(Payment.paid_on >= start, Payment.paid_on <= end).order_by(Payment.paid_on, Payment.id))
    for p, i in session.execute(q):
        out.append([p.paid_on.strftime("%d/%m/%Y"), f"PT-{i.id:04d}", names.get(i.student_id), cnames.get(i.class_id),
                    f"{i.from_date:%d/%m/%Y} - {i.to_date:%d/%m/%Y}", p.amount, p.method, p.note or "", p.created_by or ""])
    return out


def invoices_csv_rows(session: Session, start: date, end: date) -> list[list]:
    """Danh sách phiếu thu lập trong khoảng ngày (theo ngày lập)."""
    names = dict(session.execute(select(Student.id, Student.name)).all())
    cnames = dict(session.execute(select(ClassRoom.id, ClassRoom.name)).all())
    invs = [i for i in session.scalars(select(Invoice).order_by(Invoice.created_at, Invoice.id))
            if start <= i.created_at.date() <= end]
    paid = paid_map(session, [i.id for i in invs])
    out = [["Mã phiếu", "Ngày lập", "Học viên", "Lớp", "Từ ngày", "Đến ngày", "Số buổi/tháng", "Tiền học", "Giảm trừ",
            "Phải thu", "Đã thu", "Còn lại", "Trạng thái", "Ghi chú"]]
    for i in invs:
        n = session.scalar(select(func.count()).select_from(InvoiceItem).where(InvoiceItem.invoice_id == i.id))
        total = i.amount - i.discount
        got = paid.get(i.id, 0)
        out.append([f"PT-{i.id:04d}", i.created_at.strftime("%d/%m/%Y"), names.get(i.student_id), cnames.get(i.class_id),
                    i.from_date.strftime("%d/%m/%Y"), i.to_date.strftime("%d/%m/%Y"), n, i.amount, i.discount, total, got,
                    max(0, total - got), STATUS_NAMES[status(total, got)], i.note or ""])
    return out
