"""Lớp học: lịch cố định hằng tuần tự sinh buổi học, buổi học bù, báo nghỉ, dời buổi, học viên và điểm danh.

Buổi sinh từ lịch cố định nhớ "ô lịch" gốc (`slot_date`, `slot_start`) nên dời buổi sang ngày khác không làm
sinh lại buổi cũ. Lớp không có ngày kết thúc thì buổi được sinh dần tới ngày mà lịch đang xem.
Điểm danh: buổi đã qua mà chưa điểm danh học viên nào thì coi như học viên có mặt.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import Attendance, ClassMember, ClassPrice, ClassRoom, ClassSession, Invoice, InvoiceItem, Student

WEEKDAYS = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]
ATT = {"co": "Có mặt", "phep": "Nghỉ có phép", "vang": "Vắng không phép"}
FEE_MODES = {"buoi": "Theo buổi", "thang": "Trọn gói tháng"}
MAX_AHEAD = 400  # sinh buổi xa nhất bao nhiêu ngày sau hôm nay
MAX_RANGE = 400  # một lần xem lịch tối đa bao nhiêu ngày

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ClassError(Exception):
    pass


def today() -> date:
    return date.today()


# ---------- Lịch cố định ----------


def clean_schedule(slots: list[dict]) -> list[dict]:
    """Kiểm tra và chuẩn hoá lịch cố định: mỗi ô gồm thứ (0 = thứ Hai), giờ bắt đầu, giờ kết thúc."""
    out = []
    for s in slots:
        try:
            wd = int(s["wd"])
            start, end = str(s["start"]).strip(), str(s["end"]).strip()
        except (KeyError, TypeError, ValueError):
            raise ClassError("mỗi ô lịch cần thứ, giờ bắt đầu và giờ kết thúc")
        if not 0 <= wd <= 6:
            raise ClassError("thứ trong tuần không hợp lệ")
        check_times(start, end)
        out.append({"wd": wd, "start": start, "end": end})
    keys = [(s["wd"], s["start"]) for s in out]
    if len(set(keys)) != len(keys):
        raise ClassError("lịch cố định có hai ô trùng thứ và giờ bắt đầu")
    return sorted(out, key=lambda s: (s["wd"], s["start"]))


def check_times(start: str, end: str) -> None:
    if not TIME_RE.match(start) or not TIME_RE.match(end):
        raise ClassError("giờ phải có dạng HH:MM, ví dụ 18:00")
    if end <= start:
        raise ClassError("giờ kết thúc phải sau giờ bắt đầu")


def schedule_text(slots: list[dict]) -> str:
    return ", ".join(f"{WEEKDAYS[s['wd']]} {s['start']}–{s['end']}" for s in slots)


def touched(session: Session, s: ClassSession) -> bool:
    """Buổi đã có dữ liệu người dùng nhập (không được tự xoá khi đổi lịch)."""
    if s.slot_date is None or s.cancelled or s.note or s.homework or exams_of(s) or docs_of(s):
        return True
    if s.day != s.slot_date or s.time_start != s.slot_start:
        return True
    return session.scalar(select(Attendance.session_id).where(Attendance.session_id == s.id).limit(1)) is not None


def ensure_sessions(session: Session, cls: ClassRoom, until: date) -> int:
    """Sinh các buổi theo lịch cố định tới ngày `until` (không quá ngày kết thúc của lớp). Trả về số buổi mới."""
    until = min(until, today() + timedelta(days=MAX_AHEAD))
    if cls.end_date:
        until = min(until, cls.end_date)
    since = cls.start_date
    if cls.generated_until is not None:
        since = max(since, cls.generated_until + timedelta(days=1))
    if since > until or cls.archived:
        return 0
    have = {
        (d, t)
        for d, t in session.execute(
            select(ClassSession.slot_date, ClassSession.slot_start).where(
                ClassSession.class_id == cls.id, ClassSession.slot_date >= since, ClassSession.slot_date <= until
            )
        )
    }
    by_wd: dict[int, list[dict]] = {}
    for s in cls.schedule or []:
        by_wd.setdefault(s["wd"], []).append(s)
    n = 0
    d = since
    while d <= until:
        for s in by_wd.get(d.weekday(), []):
            if (d, s["start"]) in have:
                continue
            session.add(ClassSession(class_id=cls.id, day=d, time_start=s["start"], time_end=s["end"],
                                     slot_date=d, slot_start=s["start"]))
            n += 1
        d += timedelta(days=1)
    cls.generated_until = until
    return n


def reschedule(session: Session, cls: ClassRoom, effective: date, old_start: date | None = None) -> int:
    """Sau khi đổi lịch cố định / ngày bắt đầu / ngày kết thúc: xoá các buổi tự sinh chưa có dữ liệu mà không còn
    khớp lịch mới (từ ngày `effective`, cùng mọi buổi ngoài khoảng ngày của lớp) rồi sinh lại. Trả về số buổi đã xoá."""
    slots = {(s["wd"], s["start"]) for s in cls.schedule or []}
    removed = 0
    rows = session.scalars(select(ClassSession).where(ClassSession.class_id == cls.id,
                                                      ClassSession.slot_date.is_not(None)))
    for s in rows:
        outside = s.slot_date < cls.start_date or (cls.end_date is not None and s.slot_date > cls.end_date)
        stale = s.slot_date >= effective and (s.slot_date.weekday(), s.slot_start) not in slots
        if (outside or stale) and not touched(session, s):
            session.delete(s)
            removed += 1
    session.flush()
    regen = max(effective, cls.start_date)
    if old_start is not None and cls.start_date < old_start:
        regen = min(regen, cls.start_date)
    if cls.generated_until is not None:
        cls.generated_until = min(cls.generated_until, regen - timedelta(days=1))
    return removed


# ---------- Học phí ----------


def prices(session: Session, class_id: int) -> list[ClassPrice]:
    return list(session.scalars(select(ClassPrice).where(ClassPrice.class_id == class_id)
                                .order_by(ClassPrice.from_date)))


def price_on(rows: list[ClassPrice], day: date) -> int | None:
    """Mức học phí áp dụng cho ngày `day` (mức có ngày áp dụng gần nhất, không sau `day`)."""
    cur = None
    for p in rows:
        if p.from_date <= day:
            cur = p.price
    if cur is None and rows:
        cur = rows[0].price  # buổi trước mức giá đầu tiên: dùng mức đầu tiên
    return cur


def set_price(session: Session, cls: ClassRoom, price: int, from_date: date) -> None:
    """Đặt học phí từ ngày `from_date`; trùng ngày thì sửa mức đó."""
    if price < 0:
        raise ClassError("học phí không được âm")
    row = session.scalar(select(ClassPrice).where(ClassPrice.class_id == cls.id, ClassPrice.from_date == from_date))
    if row is None:
        session.add(ClassPrice(class_id=cls.id, from_date=from_date, price=price))
    else:
        row.price = price


# ---------- Học viên ----------


def members(session: Session, class_id: int) -> list[tuple[ClassMember, Student]]:
    rows = session.execute(
        select(ClassMember, Student).join(Student, Student.id == ClassMember.student_id)
        .where(ClassMember.class_id == class_id).order_by(Student.name)
    )
    return [(m, st) for m, st in rows]


def members_on(all_members: list[tuple[ClassMember, Student]], day: date) -> list[tuple[ClassMember, Student]]:
    return [(m, st) for m, st in all_members if m.joined <= day and (m.left_on is None or m.left_on >= day)]


def add_member(session: Session, cls: ClassRoom, student: Student, joined: date | None) -> ClassMember:
    if session.scalar(select(ClassMember).where(ClassMember.class_id == cls.id,
                                                ClassMember.student_id == student.id)) is not None:
        raise ClassError(f"{student.name} đã ở trong lớp")
    m = ClassMember(class_id=cls.id, student_id=student.id, joined=joined or max(cls.start_date, today()))
    session.add(m)
    return m


# ---------- Buổi học ----------


def is_past(s: ClassSession, now: datetime | None = None) -> bool:
    """Buổi đã bắt đầu (tính là đã dạy nếu không báo nghỉ)."""
    now = now or datetime.now()
    return (s.day, s.time_start) <= (now.date(), now.strftime("%H:%M"))


def attendance_map(session: Session, ids: list[int]) -> dict[int, dict[int, str]]:
    out: dict[int, dict[int, str]] = {}
    if not ids:
        return out
    for a in session.scalars(select(Attendance).where(Attendance.session_id.in_(ids))):
        out.setdefault(a.session_id, {})[a.student_id] = a.status
    return out


def set_attendance(session: Session, s: ClassSession, items: dict[int, str], allowed: set[int]) -> None:
    for sid, status in items.items():
        if sid not in allowed:
            raise ClassError(f"học viên #{sid} không học lớp này vào ngày {s.day:%d/%m/%Y}")
        if status not in ATT:
            raise ClassError(f"trạng thái điểm danh không hợp lệ: {status}")
        row = session.get(Attendance, (s.id, sid))
        if row is None:
            session.add(Attendance(session_id=s.id, student_id=sid, status=status))
        else:
            row.status = status


def delete_session(session: Session, s: ClassSession) -> None:
    """Xoá hẳn một buổi (chỉ buổi học bù thêm tay; buổi theo lịch cố định thì báo nghỉ)."""
    if s.slot_date is not None:
        raise ClassError("buổi theo lịch cố định không xoá được, hãy báo nghỉ")
    if is_billed(session, s):
        raise ClassError("buổi này đã nằm trong phiếu thu; hãy xoá phiếu trước")
    session.execute(delete(Attendance).where(Attendance.session_id == s.id))
    session.delete(s)


def is_billed(session: Session, s: ClassSession) -> bool:
    return session.scalar(select(InvoiceItem.id).where(InvoiceItem.session_id == s.id).limit(1)) is not None


def delete_class(session: Session, cls: ClassRoom) -> None:
    if session.scalar(select(Invoice.id).where(Invoice.class_id == cls.id).limit(1)) is not None:
        raise ClassError("lớp đã có phiếu thu; hãy lưu trữ lớp thay vì xoá")
    ids = list(session.scalars(select(ClassSession.id).where(ClassSession.class_id == cls.id)))
    if ids:
        session.execute(delete(Attendance).where(Attendance.session_id.in_(ids)))
    session.execute(delete(ClassSession).where(ClassSession.class_id == cls.id))
    session.execute(delete(ClassMember).where(ClassMember.class_id == cls.id))
    session.execute(delete(ClassPrice).where(ClassPrice.class_id == cls.id))
    session.delete(cls)


def delete_student(session: Session, st: Student) -> None:
    if session.scalar(select(Attendance.session_id).where(Attendance.student_id == st.id).limit(1)) is not None:
        raise ClassError(f"{st.name} đã có điểm danh; hãy cho nghỉ học ở lớp (ngày nghỉ) thay vì xoá")
    if session.scalar(select(Invoice.id).where(Invoice.student_id == st.id).limit(1)) is not None:
        raise ClassError(f"{st.name} đã có phiếu thu, không xoá được")
    session.execute(delete(ClassMember).where(ClassMember.student_id == st.id))
    session.delete(st)


# ---------- Bài tập về nhà, chuyên đề, học viên xem lớp của mình ----------


def next_session_day(session: Session, s: ClassSession) -> date:
    """Ngày buổi học kế tiếp của lớp (không tính buổi nghỉ); không có thì 7 ngày sau."""
    cls = session.get(ClassRoom, s.class_id)
    if cls is not None:
        ensure_sessions(session, cls, s.day + timedelta(days=60))
    nxt = session.scalar(select(ClassSession.day).where(
        ClassSession.class_id == s.class_id, ClassSession.cancelled.is_(False),
        (ClassSession.day > s.day) | ((ClassSession.day == s.day) & (ClassSession.time_start > s.time_start)))
        .order_by(ClassSession.day, ClassSession.time_start).limit(1))
    return nxt or s.day + timedelta(days=7)


def my_memberships(session: Session, user_id: int) -> list[tuple[ClassMember, Student, ClassRoom]]:
    """Các lớp của tài khoản học viên (qua học viên đã liên kết tài khoản)."""
    rows = session.execute(
        select(ClassMember, Student, ClassRoom)
        .join(Student, Student.id == ClassMember.student_id)
        .join(ClassRoom, ClassRoom.id == ClassMember.class_id)
        .where(Student.user_id == user_id, ClassRoom.archived.is_(False))
        .order_by(ClassRoom.name)
    )
    return [(m, st, c) for m, st, c in rows]


def my_sessions(session: Session, user_id: int, start: date | None = None,
                end: date | None = None) -> list[tuple[ClassSession, ClassMember]]:
    """Buổi học của các lớp học viên đang theo, trong thời gian học viên ở lớp."""
    out = []
    for m, _st, c in my_memberships(session, user_id):
        lo = max(m.joined, start) if start else m.joined
        hi = min(x for x in (m.left_on, end) if x is not None) if (m.left_on or end) else None
        if end is not None:
            ensure_sessions(session, c, end)
        q = select(ClassSession).where(ClassSession.class_id == c.id, ClassSession.day >= lo)
        if hi is not None:
            q = q.where(ClassSession.day <= hi)
        out += [(s, m) for s in session.scalars(q)]
    out.sort(key=lambda x: (x[0].day, x[0].time_start))
    return out


def exams_of(s: ClassSession) -> list[int]:
    """Các đề giao làm bài tập về nhà của buổi (theo thứ tự giao)."""
    if s.exam_ids is not None:
        return [int(x) for x in s.exam_ids]
    return [s.exam_id] if s.exam_id else []


def docs_of(s: ClassSession) -> list[int]:
    """Các chuyên đề gắn vào buổi."""
    if s.topic_doc_ids is not None:
        return [int(x) for x in s.topic_doc_ids]
    return [s.topic_doc_id] if s.topic_doc_id else []


def _uniq(ids: list[int]) -> list[int]:
    return list(dict.fromkeys(int(x) for x in ids))


def set_exams(s: ClassSession, ids: list[int]) -> None:
    s.exam_ids = _uniq(ids)
    s.exam_id = s.exam_ids[0] if s.exam_ids else None


def set_docs(s: ClassSession, ids: list[int]) -> None:
    s.topic_doc_ids = _uniq(ids)
    s.topic_doc_id = s.topic_doc_ids[0] if s.topic_doc_ids else None


def homework_exam_ids(session: Session, user_id: int) -> set[int]:
    """Đề được giao làm bài tập về nhà cho học viên này (mở riêng cho học viên dù đề chưa mở chung)."""
    return {e for s, _ in my_sessions(session, user_id) if not s.cancelled for e in exams_of(s)}


def topic_doc_ids(session: Session, user_id: int) -> set[int]:
    return {d for s, _ in my_sessions(session, user_id) if not s.cancelled for d in docs_of(s)}
