"""API web (FastAPI) cho ngân hàng câu hỏi. Chạy: `nhd serve`."""

from __future__ import annotations

import csv
import logging
import io
import random
import shutil
import tempfile
import threading
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import aigen, billing, classes, legacy_import, llm, chuyende, folders, overview, params, theory, theorygen, auth, backup, bank, builds, figures, generator, practice, render, serialize, subjects
from .compile import compile_tex, latex_available
from .db import get_url, upgrade_schema
from .models import (
    ROLE_NAMES,
    VariantGroup,
    AnswerRequest,
    Attempt,
    Base,
    Choice,
    BuildStatus,
    Exam,
    Folder,
    ExamTemplate,
    GenerationBatch,
    Level,
    Question,
    QuestionLog,
    QuestionType,
    Role,
    Setting,
    AiConfig,
    Attendance,
    ClassMember,
    Invoice,
    InvoiceItem,
    Payment,
    ClassRoom,
    ClassSession,
    Student,
    Status,
    TheoryLog,
    TopicDoc,
    User,
)
from .parser import ParsedQuestion, parse_text
from .serialize import NEW_TEMPLATE, question_to_ex

WEB_DIST = Path(__file__).parent / "web"
COOKIE = "nhd_session"

# Cài đặt chung và giá trị mặc định
SETTINGS = {
    "student_quick": False,  # học viên được luyện nhanh từ ngân hàng (chỉ câu đã duyệt)
}

LOG_ACTIONS = {
    "tao": "Tạo câu",
    "sua": "Sửa",
    "duyet": "Duyệt",
    "bo-duyet": "Chuyển về nháp",
    "xoa": "Xoá",
    "import": "Import",
    "hang-loat": "Sửa hàng loạt",
    "nhom": "Đổi nhóm biến thể",
}


# ---------- Dữ liệu trả về ----------


def question_json(q: Question, full: bool = True) -> dict:
    data = {
        "code": q.code,
        "type": q.type.value,
        "level": q.level.value if q.level else None,
        "status": q.status.value,
        "stem": q.stem_latex,
        "tags": [{"path": t.path, "names": bank.tag_names(t)} for t in q.tags],
        "updated_at": q.updated_at.isoformat(timespec="seconds") if q.updated_at else None,
        "variant_group": q.variant_group,
        "check_note": q.check_note,
        "params": q.params,
        "passage": {"code": q.passage_code, "pos": q.passage_pos} if q.passage_code else None,
    }
    if full:
        data.update(
            choices=[{"content": c.content_latex, "correct": c.is_correct, "pinned": c.pinned} for c in q.choices],
            short_answer=q.short_answer,
            solution=q.solution_latex,
            source=q.source,
            ex_id=q.ex_id,
            version=q.version,
            ex_source=question_to_ex(q),
        )
    if q.params:
        data["sample"] = param_sample(q, full)
    return data


def param_sample(q: Question, full: bool) -> dict | None:
    """Một bộ số cố định theo mã câu để hiển thị câu tham số trong danh sách (thay vì {{a}})."""
    try:
        inst = params.instantiate_question(q, random.Random(zlib.crc32(q.code.encode())))
    except params.ParamError:
        return None
    out = instance_json(inst)
    return out if full else {"values": out["values"], "stem": out["stem"]}


def instance_json(inst: params.Instance) -> dict:
    return {"values": inst.values_text(), "stem": inst.stem, "short_answer": inst.short_answer,
            "solution": inst.solution,
            "choices": [{"content": c, "correct": ok, "pinned": pin} for c, ok, pin in inst.choices]}


def param_report(pq: ParsedQuestion) -> dict | None:
    """Câu tham số: chạy thử 200 lần bốc số, kèm 3 bản mẫu để người soạn xem trước khi duyệt."""
    if not pq.params:
        return None
    rep = params.check(pq.type, pq.params, pq.stem, [(c.content, c.is_correct, c.pinned) for c in pq.choices],
                       pq.short_answer, pq.solution)
    return {"ok": rep.ok, "errors": rep.errors, "warnings": rep.warnings, "tried": rep.tried, "valid": rep.valid,
            "distinct": rep.distinct, "domain": rep.domain, "reasons": rep.reasons,
            "samples": [instance_json(i) for i in rep.samples]}


def parsed_json(pq: ParsedQuestion, report: bool = False) -> dict:
    return {
        "params": pq.params,
        "param_report": param_report(pq) if report else None,
        "line": pq.line,
        "type": pq.type.value,
        "level": pq.level.value if pq.level else None,
        "code": pq.code,
        "tags": pq.tags,
        "stem": pq.stem,
        "choices": [{"content": c.content, "correct": c.is_correct, "pinned": c.pinned} for c in pq.choices],
        "short_answer": pq.short_answer,
        "solution": pq.solution,
        "errors": pq.errors,
        "warnings": pq.warnings,
        "passage": {"code": pq.passage.code, "instruction": pq.passage.instruction, "content": pq.passage.content,
                    "pos": pq.passage_pos, "size": pq.passage.size, "line": pq.passage.line}
        if pq.passage is not None else None,
    }


# ---------- Dữ liệu gửi lên ----------


class SourceIn(BaseModel):
    source: str


class FigureIn(BaseModel):
    code: str


class SaveIn(BaseModel):
    source: str
    status: Status | None = None


class BulkIn(BaseModel):
    codes: list[str]
    add_tag: str | None = None  # "Lớp 12 / Vectơ"
    set_tag: str | None = None  # thay mọi thẻ cũ bằng thẻ này
    level: Level | None = None
    status: Status | None = None


class CodesIn(BaseModel):
    codes: list[str]


class MoveTagIn(BaseModel):
    source: str = Field(min_length=1)  # tên hoặc slug, ví dụ "Đại học / Giải tích"
    target: str = Field(min_length=1)  # tên, ví dụ "Giải tích 1 / Chương 1. Hàm số một biến số"


class ImportIn(BaseModel):
    source: str
    filename: str | None = None
    only: list[int] | None = None
    extra_tag: str | None = None
    default_level: Level | None = None
    status: Status = Status.APPROVED


class PickIn(BaseModel):
    tag: str | None = None
    level: Level | None = None
    count: int = Field(1, ge=1, le=200)
    # chủ đề đọc hiểu / điền từ: lấy `passages` đoạn văn trọn cụm (bỏ qua mức độ và count)
    passages: int | None = Field(None, ge=1, le=20)


class SectionIn(BaseModel):
    name: str = ""
    type: QuestionType
    points: float | None = None
    shuffle: bool = True
    pick: list[PickIn] = []
    ids: list[str] = []


class ExamIn(BaseModel):
    title: str = Field(min_length=1)
    mon: str = "Toán"  # môn học: dòng "Mọi thẻ" chỉ lấy câu của môn này
    vary: bool = True  # đổi biến thể mỗi lần học viên làm
    chua: Literal["it", "vua", "nhieu"] | None = None  # bản chữa đề (dòng kẻ chấm sau mỗi câu)
    folder_id: int | None = None  # lưu vào thư mục trong kho đề
    date: str | None = None
    duration: int | None = None
    variants: int = Field(1, ge=1, le=30)
    first_code: int = 101
    seed: int | None = None
    sections: list[SectionIn] = Field(min_length=1)


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    mon: str | None = None  # môn học của khung (khung cũ: Toán)
    duration: int | None = None
    variants: int | None = Field(None, ge=1, le=30)
    sections: list[SectionIn] = Field(min_length=1)


class AvailabilityIn(BaseModel):
    sections: list[SectionIn]
    mon: str | None = None


def exam_spec(body: ExamIn) -> dict:
    """Chuyển dữ liệu gửi lên thành cấu hình đề giống file TOML của dòng lệnh."""
    data = body.model_dump(mode="json", exclude_none=True)
    data["seed"] = body.seed if body.seed is not None else random.randint(1, 10**6)
    data["section"] = data.pop("sections")
    data.pop("folder_id", None)  # thư mục lưu ở cột riêng, không thuộc cấu hình đề
    return data


def build_json(exam_id: int, b) -> dict:
    return {
        "name": b.name,
        "kind": b.kind,
        "variant_code": b.variant_code,
        "status": b.status.value,
        "cached": b.cached,
        "error": b.error,
        "error_question": b.error_question,
        "url": f"/api/exams/{exam_id}/files/{b.name}.pdf" if b.status == BuildStatus.DONE else None,
    }


def template_config(body: TemplateIn) -> dict:
    """Cấu hình khung đề: bỏ câu chọn tay (thuộc về từng đề) và dòng ma trận trống."""
    data = body.model_dump(mode="json", exclude_none=True, exclude={"name", "description"})
    for sec in data["sections"]:
        sec.pop("ids", None)
        sec["pick"] = [p for p in sec["pick"] if p.get("count")]
    return data


def template_json(t: ExamTemplate) -> dict:
    sections = t.config.get("sections", [])
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "updated_at": t.updated_at.isoformat(timespec="seconds"),
        "n_questions": sum(p.get("count", 0) for sec in sections for p in sec.get("pick", []) if not p.get("passages")),
        **t.config,
    }


def exam_json(exam: Exam, full: bool = False) -> dict:
    counts = {s.value: 0 for s in BuildStatus}
    for b in exam.builds:
        counts[b.status.value] += 1
    data = {
        "id": exam.id,
        "title": exam.title,
        "date": exam.exam_date,
        "duration": exam.duration,
        "created_at": exam.created_at.isoformat(timespec="seconds"),
        "n_variants": len(exam.variants),
        "n_questions": len(exam.items),
        "builds": counts,
        "published": bool(exam.published),
        "vary": bool(exam.vary),
        "chua": (exam.config or {}).get("chua"),
        "mon": (exam.config or {}).get("mon") or subjects.TOAN,
        "folder_id": exam.folder_id,
    }
    if full:
        data.update(
            config=exam.config,
            variants=[{"code": v.code, "answer_key": v.answer_key, "data": v.data} for v in exam.variants],
            files=[build_json(exam.id, b) for b in exam.builds],
        )
    return data


class FolderIn(BaseModel):
    kind: Literal["de", "chuyende"] = "de"
    mon: str = "Toán"
    name: str = Field(min_length=1, max_length=200)
    parent_id: int | None = None


class FolderUpdateIn(BaseModel):
    name: str | None = None
    parent_id: int | None = None  # chỉ đổi khi có trong yêu cầu (null: lên cấp gốc)


class FolderQuickIn(BaseModel):
    kind: Literal["de", "chuyende"] = "de"
    mon: str = "Toán"


class MoveManyIn(BaseModel):
    kind: Literal["de", "chuyende"] = "de"
    ids: list[int] = Field(min_length=1, max_length=1000)
    folder_id: int | None = None


class MoveIn(BaseModel):
    folder_id: int | None = None  # null: bỏ khỏi thư mục (Chưa phân loại)


class SpaceIn(BaseModel):
    size: str | None = None  # "it" | "vua" | "nhieu" | None (không thêm khoảng chữa bài)


class QuickIn(BaseModel):
    title: str | None = None
    tag: str | None = None
    mon: str | None = None
    level: Level | None = None
    mcq: int = Field(0, ge=0, le=100)
    tf: int = Field(0, ge=0, le=50)
    short: int = Field(0, ge=0, le=50)
    essay: int = Field(0, ge=0, le=20)
    duration: int | None = Field(None, ge=1, le=600)


class AttemptIn(BaseModel):
    exam_id: int | None = None
    variant: str | None = None
    timed: bool = True
    quick: QuickIn | None = None
    retry_of: int | None = None


class AnswersIn(BaseModel):
    answers: dict[str, Any] = {}


def attempt_json(a: Attempt, full: bool = False) -> dict:
    end = practice.deadline(a)
    data = {
        "id": a.id,
        "kind": a.kind,
        "title": a.title,
        "exam_id": a.exam_id,
        "variant_code": a.variant_code,
        "duration": a.duration,
        "started_at": a.started_at.isoformat(timespec="seconds"),
        "deadline": end.isoformat(timespec="seconds") if end else None,
        "submitted_at": a.submitted_at.isoformat(timespec="seconds") if a.submitted_at else None,
        "late": practice.is_late(a),
        "score": a.score,
        "max_score": a.max_score,
        "n_questions": sum(len(s["questions"]) for s in a.data["sections"]),
        "user_id": a.user_id,
    }
    if full:
        done = a.submitted_at is not None
        data["data"] = a.data if done else practice.public_data(a.data)
        data["answers"] = a.answers
        data["results"] = (
            {f"{it.section}.{it.position}": {"points": it.points, "max_points": it.max_points, "correct": it.correct} for it in a.items}
            if done
            else None
        )
        data["server_time"] = datetime.now().isoformat(timespec="seconds")
    return data


class GenParamsIn(BaseModel):
    grade: str
    topic: str
    dang: str | None = None
    level: Level
    type: QuestionType = QuestionType.MCQ
    count: int = Field(10, ge=1, le=aigen.MAX_COUNT)
    notes: str | None = None
    figure: bool = False
    variant_of: str | None = None  # mã câu gốc khi sinh biến thể
    param: bool = False  # soạn mẫu câu tham số


class GenCheckIn(BaseModel):
    params: GenParamsIn
    output: str


class GenRowsIn(BaseModel):
    rows: list[GenParamsIn] = Field(min_length=1, max_length=200)


class GenMultiCheckIn(GenRowsIn):
    output: str


class GenMultiIn(GenRowsIn):
    mode: str = Field("api", pattern="^(api|manual)$")
    model: str | None = Field(None, max_length=100)  # mô hình AI (Claude / Gemini / DeepSeek), trống = mặc định
    output: str | None = None
    group_id: str | None = None  # dán tay nhiều phần: phần sau gộp vào đợt của phần trước


class VariantPlanIn(BaseModel):
    tag: str | None = None  # theo chủ đề / dạng (đường dẫn thẻ)
    levels: list[Level] = []
    types: list[QuestionType] = []
    exam_id: int | None = None  # theo đề đã ghép
    codes: list[str] = Field([], max_length=2000)  # theo các câu đang chọn
    q: str | None = None  # tìm như ở ngân hàng: nội dung, mã câu, hoặc nhiều mã cách nhau bằng dấu phẩy
    computational_only: bool = False


class VariantRunIn(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=aigen.MAX_SOURCES)
    per: int = Field(5, ge=1, le=aigen.MAX_PER)
    notes: str | None = None
    mode: str = Field("api", pattern="^(api|manual)$")
    model: str | None = Field(None, max_length=100)  # mô hình AI (Claude / Gemini / DeepSeek), trống = mặc định
    output: str | None = None
    group_id: str | None = None
    param: bool = False  # chuyển các câu gốc thành câu tham số (mỗi câu một mẫu)


class GenBatchIn(BaseModel):
    params: GenParamsIn
    mode: str = Field("api", pattern="^(api|manual)$")
    model: str | None = Field(None, max_length=100)  # mô hình AI (Claude / Gemini / DeepSeek), trống = mặc định
    output: str | None = None


def batch_json(b: GenerationBatch, full: bool = False, n_pending: int | None = None) -> dict:
    items = b.items or []
    data = {
        "id": b.id,
        "user_id": b.user_id,
        "username": b.username,
        "group_id": b.group_id,
        "mode": b.mode,
        "status": b.status.value,
        "params": b.params,
        "model": b.model,
        "source": b.source,
        "created_at": b.created_at.isoformat(timespec="seconds"),
        "finished_at": b.finished_at.isoformat(timespec="seconds") if b.finished_at else None,
        "error": b.error,
        "usage": b.usage,
        "n_added": sum(1 for it in items if it.get("code")),
        "n_duplicate": sum(1 for it in items if it["state"] == "duplicate"),
        "n_error": sum(1 for it in items if it["state"] == "error"),
    }
    if n_pending is not None:
        data["n_pending"] = n_pending  # câu của lần sinh còn ở trạng thái nháp
    if full:
        data.update(system_prompt=b.system_prompt, user_prompt=b.user_prompt, output=b.output, items=items)
    return data


class SetupIn(BaseModel):
    username: str
    password: str
    display_name: str | None = None


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


class UserIn(BaseModel):
    username: str
    password: str
    role: Role
    display_name: str | None = None


class UserUpdateIn(BaseModel):
    display_name: str | None = None
    role: Role | None = None
    active: bool | None = None
    password: str | None = None


class PublishIn(BaseModel):
    published: bool


class AiSettingsIn(BaseModel):
    provider: str | None = None
    key: str | None = Field(None, max_length=500)  # "" là xoá khoá nhập trên web
    models: str | None = Field(None, max_length=1000)  # mã mô hình cách nhau bằng dấu phẩy, "" là về mặc định
    default: str | None = Field(None, max_length=100)


class AiTestIn(BaseModel):
    provider: str | None = None
    model: str | None = Field(None, max_length=100)


class PublishManyIn(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=1000)
    published: bool


class GroupLabelIn(BaseModel):
    label: str = Field("", max_length=300)


class SetGroupIn(BaseModel):
    group: str | None = None  # None: tách khỏi nhóm


class MergeGroupIn(BaseModel):
    codes: list[str] = Field(min_length=2, max_length=500)
    label: str | None = Field(None, max_length=300)


def group_json(session: Session, g: VariantGroup, members: bool = False) -> dict:
    data = {"code": g.code, "origin_code": g.origin_code, "label": g.label,
            "level": g.level.value if g.level else None, "type": g.type.value if g.type else None,
            "n": bank.group_size(session, g.code)}
    if members:
        rows = session.scalars(select(Question).where(Question.variant_group == g.code).order_by(Question.id))
        data["members"] = [{"code": q.code, "status": q.status.value} for q in rows]
    return data


class VaryIn(BaseModel):
    vary: bool


class TheoryParseIn(BaseModel):
    source: str
    path: str | None = None  # chủ đề mặc định (trang soạn theo chủ đề, hoặc chọn khi import)


class TheorySaveIn(BaseModel):
    path: str
    source: str
    approve: bool = False


class TheoryImportIn(BaseModel):
    source: str
    path: str | None = None
    filename: str | None = None
    mode: str = Field("append", pattern="^(append|replace)$")
    approve: bool = False
    only: list[str] | None = None  # chỉ import các chủ đề này (đường dẫn)


class TheoryPathIn(BaseModel):
    path: str


class TheoryGenIn(BaseModel):
    paths: list[str] = Field(min_length=1)
    general: bool | None = None  # None: tự chọn phần còn thiếu của chủ đề
    dang: list[str] | None = None  # chỉ khi một chủ đề; None: các dạng còn thiếu (hoặc tất cả nếu all_parts)
    all_parts: bool = False  # soạn cả chủ đề, kể cả phần đã có
    examples: int = Field(2, ge=0, le=4)
    note: str = ""
    mode: str = Field("api", pattern="^(api|manual)$")
    model: str | None = Field(None, max_length=100)  # mô hình AI (Claude / Gemini / DeepSeek), trống = mặc định
    output: str | None = None


class TopicDocIn(BaseModel):
    title: str = ""
    folder_id: int | None = None  # lưu vào thư mục trong danh sách chuyên đề
    date: str | None = None
    parts: list[dict] = Field(default_factory=list)
    levels: dict[str, int] | None = None
    mixed: dict[str, int] | None = None
    types: list[str] | None = None
    seed: int | None = None


class DecisionIn(BaseModel):
    status: str = Field(pattern="^(approved|rejected)$")
    note: str | None = None

# ---------- Lớp học ----------


class SlotIn(BaseModel):
    wd: int
    start: str
    end: str


class ClassIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    mon: str | None = None
    color: str = "#1f5fbf"
    schedule: list[SlotIn] = []
    start_date: date
    end_date: date | None = None
    fee_mode: Literal["buoi", "thang"] = "buoi"
    price: int = Field(0, ge=0)
    absent_charge: bool = True
    note: str | None = None


class ClassUpdateIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    mon: str | None = None
    color: str | None = None
    schedule: list[SlotIn] | None = None
    start_date: date | None = None
    end_date: date | None = None
    fee_mode: Literal["buoi", "thang"] | None = None
    absent_charge: bool | None = None
    note: str | None = None
    archived: bool | None = None
    # đổi lịch cố định áp dụng từ ngày này (mặc định hôm nay); các buổi trước giữ nguyên
    apply_from: date | None = None


class PriceIn(BaseModel):
    price: int = Field(ge=0)
    from_date: date


class StudentIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str | None = None
    parent_name: str | None = None
    parent_phone: str | None = None
    note: str | None = None
    user_id: int | None = None


class StudentUpdateIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    phone: str | None = None
    parent_name: str | None = None
    parent_phone: str | None = None
    note: str | None = None
    user_id: int | None = None


class MemberIn(BaseModel):
    student_id: int | None = None
    student: StudentIn | None = None  # học viên mới
    joined: date | None = None


class MemberUpdateIn(BaseModel):
    joined: date | None = None
    left_on: date | None = None


class SessionIn(BaseModel):
    day: date
    time_start: str
    time_end: str
    note: str | None = None


class SessionUpdateIn(BaseModel):
    day: date | None = None
    time_start: str | None = None
    time_end: str | None = None
    note: str | None = None
    homework: str | None = None
    cancelled: bool | None = None
    cancel_reason: str | None = None
    exam_ids: list[int] | None = None  # các đề làm bài tập về nhà (thay cả danh sách); [] hoặc null: bỏ hết
    topic_doc_ids: list[int] | None = None  # các chuyên đề (thay cả danh sách)
    exam_id: int | None = None  # cách cũ: một đề; null: bỏ
    topic_doc_id: int | None = None  # cách cũ: một chuyên đề; null: bỏ
    due_date: date | None = None  # hạn làm đề; để trống khi gắn đề thì lấy ngày buổi học kế tiếp


class AttendanceIn(BaseModel):
    # mã học viên -> "co" | "phep" | "vang"; null: bỏ điểm danh (về mặc định có mặt)
    items: dict[int, Literal["co", "phep", "vang"] | None]


class LegacyImportIn(BaseModel):
    data: dict
    mark_paid: bool = False
    dry_run: bool = True


class BillingIn(BaseModel):
    class_id: int
    mode: Literal["all", "range", "pick"] = "all"
    start: date | None = None
    end: date | None = None
    session_ids: list[int] = []
    months: list[str] = []


class InvoiceCreateIn(BillingIn):
    students: list[int] | None = None  # None: mọi học viên có buổi cần thu
    discounts: dict[int, int] = {}
    note: str | None = None


class PaymentIn(BaseModel):
    amount: int = Field(gt=0)
    paid_on: date
    method: str = "Tiền mặt"
    note: str | None = None


def user_json(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role.value,
        "role_name": ROLE_NAMES[u.role],
        "active": u.active,
        "created_at": u.created_at.isoformat(timespec="seconds") if u.created_at else None,
        "last_login": u.last_login.isoformat(timespec="seconds") if u.last_login else None,
    }


def log_json(r: QuestionLog) -> dict:
    return {
        "id": r.id,
        "code": r.code,
        "username": r.username,
        "action": r.action,
        "action_name": LOG_ACTIONS.get(r.action, r.action),
        "detail": r.detail,
        "has_before": r.before is not None,
        "at": r.at.isoformat(timespec="seconds"),
    }


def is_staff(user: User) -> bool:
    return user.role in (Role.ADMIN, Role.EDITOR)


def split_tag(text: str | None) -> list[str] | None:
    if not text:
        return None
    names = [p.strip() for p in text.split("/") if p.strip()]
    return names or None


def parse_one(source: str) -> ParsedQuestion:
    parsed = parse_text(source)
    if len(parsed) != 1:
        raise HTTPException(422, f"cần đúng một khối \\begin{{ex}}...\\end{{ex}}, tìm thấy {len(parsed)}")
    return parsed[0]


# ---------- Lý thuyết ----------


def theory_block_json(b, refs: dict[str, dict] | None = None) -> dict:
    """Một khối lý thuyết (đã lưu: TheoryBlock, hoặc vừa đọc: theory.ParsedBlock)."""
    saved = not isinstance(b, theory.ParsedBlock)
    ref = b.ref_code if saved else b.ref
    data = {"kind": b.kind, "kind_name": theory.KINDS.get(b.kind, b.kind), "title": b.title, "content": b.content,
            "dang": b.dang, "ref": ref, "question": (refs or {}).get(ref) if ref else None}
    if saved:
        data.update(code=b.code, status=b.status.value, source=b.source, updated_by=b.updated_by,
                    updated_at=b.updated_at.isoformat(timespec="seconds") if b.updated_at else None)
    else:
        data["line"] = b.line
    return data


def theory_refs(session: Session, blocks, approved_only: bool) -> dict[str, dict]:
    """Câu hỏi được dẫn làm ví dụ: mã -> dữ liệu để hiển thị (học viên chỉ thấy câu đã duyệt)."""
    codes = {(b.ref if isinstance(b, theory.ParsedBlock) else b.ref_code) for b in blocks}
    codes.discard(None)
    if not codes:
        return {}
    q = select(Question).where(Question.code.in_(codes))
    if approved_only:
        q = q.where(Question.status == Status.APPROVED)
    out = {}
    for row in session.scalars(q):
        data = question_json(row)
        out[row.code] = {k: data.get(k) for k in ("code", "type", "level", "status", "stem", "choices",
                                                     "short_answer", "solution", "sample")}
    return out


def theory_topic_json(t: dict) -> dict:
    return {"path": t["path"], "ten": t["ten"], "names": t["names"], "grade": t["grade"], "chuong": t["chuong"],
            "dang": t["dang"], "noi_dung": t["noi_dung"]}


def theory_parsed_json(session: Session, parsed: theory.ParsedTheory) -> dict:
    blocks = [b for sec in parsed.sections for b in sec.blocks]
    refs = theory_refs(session, blocks, approved_only=False)
    warnings = list(parsed.warnings)
    for sec in parsed.sections:
        for b in sec.blocks:
            if b.ref and b.ref not in refs:
                warnings.append((b.line, f"không có câu {b.ref} trong ngân hàng"))
    return {
        "errors": [{"line": ln, "message": m} for ln, m in parsed.errors],
        "warnings": [{"line": ln, "message": m} for ln, m in sorted(warnings)],
        "sections": [{"topic": theory_topic_json(sec.topic), "line": sec.line,
                      "blocks": [theory_block_json(b, refs) for b in sec.blocks]} for sec in parsed.sections],
    }


# ---------- Ứng dụng ----------


def create_app(db_url: str | None = None, worker: bool = False) -> FastAPI:
    url = db_url or get_url()
    engine = create_engine(url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {})
    Base.metadata.create_all(engine)
    upgrade_schema(engine)
    SessionLocal = sessionmaker(engine)
    with SessionLocal() as s:
        bank.migrate_groups(s)  # nhóm biến thể kiểu cũ (mã câu gốc) sang bảng nhóm
        bank.repair_split_tags(s)  # thẻ bị tách nhầm ở dấu phẩy trong tên chủ đề (bản cũ)
        llm.load_config({r.name: r.value for r in s.scalars(select(AiConfig))})  # khoá API nhập trên web

    def get_session() -> Iterator[Session]:
        with SessionLocal() as s:
            yield s

    stop = threading.Event()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if worker:
            builds.start_worker(SessionLocal, stop)
            aigen.start_worker(SessionLocal, stop)
        yield
        stop.set()

    app = FastAPI(title="Ngân hàng đề", lifespan=lifespan)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        # Lỗi không lường trước: ghi log đầy đủ và trả lý do ngắn để người dùng báo lại được
        logging.getLogger("nganhangde").exception("lỗi máy chủ ở %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": f"lỗi máy chủ: {type(exc).__name__}: {exc}"[:500]})
    app.state.engine = engine
    S = Depends(get_session)

    # ---------- Đăng nhập và quyền ----------
    # Mọi API trừ /api/auth/* cần đăng nhập; quyền theo vai trò kiểm tra ở từng API
    # (test_auth.py duyệt mọi đường dẫn để chắc không API nào bị bỏ sót).

    def current_user(request: Request, session: Session = S) -> User:
        user = auth.session_user(session, request.cookies.get(COOKIE))
        if user is None:
            raise HTTPException(401, "chưa đăng nhập")
        return user

    def need(*roles: Role):
        def dep(user: User = Depends(current_user)) -> User:
            if user.role not in roles:
                raise HTTPException(403, "tài khoản của bạn không có quyền này")
            return user

        return Depends(dep)

    U = Depends(current_user)
    STAFF = need(Role.ADMIN, Role.EDITOR)
    ADMIN = need(Role.ADMIN)

    def get_setting(session: Session, key: str):
        row = session.get(Setting, key)
        return row.value if row is not None else SETTINGS[key]

    def log(session: Session, user: User | None, codes, action: str, detail: str | None = None,
            before: str | None = None) -> None:
        for code in codes:
            session.add(QuestionLog(code=code, user_id=user.id if user else None,
                                    username=user.username if user else None, action=action,
                                    detail=detail, before=before))
        session.commit()

    def set_cookie(resp: Response, token: str) -> None:
        resp.set_cookie(COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True, samesite="lax")

    @app.get("/api/auth/me")
    def me(request: Request, session: Session = S):
        user = auth.session_user(session, request.cookies.get(COOKIE))
        if user is None:
            return JSONResponse({"detail": "chưa đăng nhập", "setup": not auth.has_users(session)}, status_code=401)
        data = user_json(user)
        data["settings"] = {k: get_setting(session, k) for k in SETTINGS}
        if user.role == Role.ADMIN:
            data["pending_requests"] = session.scalar(
                select(func.count(AnswerRequest.id)).where(AnswerRequest.status == "pending")
            )
        return data

    @app.post("/api/auth/setup", status_code=201)
    def setup(body: SetupIn, response: Response, session: Session = S):
        """Tạo tài khoản admin đầu tiên; chỉ dùng được khi chưa có tài khoản nào."""
        if auth.has_users(session):
            raise HTTPException(409, "đã có tài khoản, hãy đăng nhập")
        try:
            user = auth.create_user(session, body.username, body.password, Role.ADMIN, body.display_name)
        except auth.AuthError as e:
            raise HTTPException(422, str(e))
        user.last_login = datetime.now()
        session.commit()
        set_cookie(response, auth.start_session(session, user))
        return user_json(user)

    @app.post("/api/auth/login")
    def login(body: LoginIn, response: Response, session: Session = S):
        try:
            user = auth.authenticate(session, body.username, body.password)
        except auth.AuthError as e:
            raise HTTPException(401, str(e))
        set_cookie(response, auth.start_session(session, user))
        return user_json(user)

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request, response: Response, session: Session = S):
        auth.end_session(session, request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE)

    @app.post("/api/auth/password", status_code=204)
    def change_password(body: PasswordIn, request: Request, user: User = U, session: Session = S):
        if not auth.verify_password(body.old_password, user.password_hash):
            raise HTTPException(422, "mật khẩu hiện tại không đúng")
        try:
            auth.set_password(session, user, body.new_password)
        except auth.AuthError as e:
            raise HTTPException(422, str(e))
        auth.end_user_sessions(session, user.id, keep=request.cookies.get(COOKIE))

    @app.put("/api/auth/me")
    def update_me(body: UserUpdateIn, user: User = U, session: Session = S):
        if body.display_name is not None and body.display_name.strip():
            user.display_name = body.display_name.strip()
            session.commit()
        return user_json(user)

    # ---------- Người dùng (admin) ----------

    @app.get("/api/users", dependencies=[ADMIN])
    def list_users(session: Session = S):
        return [user_json(u) for u in session.scalars(select(User).order_by(User.role, User.username))]

    @app.post("/api/users", status_code=201, dependencies=[ADMIN])
    def create_user(body: UserIn, session: Session = S):
        try:
            return user_json(auth.create_user(session, body.username, body.password, body.role, body.display_name))
        except auth.AuthError as e:
            raise HTTPException(422, str(e))

    @app.put("/api/users/{user_id}")
    def update_user(user_id: int, body: UserUpdateIn, me: User = ADMIN, session: Session = S):
        u = session.get(User, user_id)
        if u is None:
            raise HTTPException(404, f"không có tài khoản #{user_id}")
        demote = (body.role is not None and body.role != Role.ADMIN) or body.active is False
        if u.role == Role.ADMIN and u.active and demote and auth.active_admins(session) <= 1:
            raise HTTPException(409, "phải còn ít nhất một admin đang hoạt động")
        if body.display_name is not None and body.display_name.strip():
            u.display_name = body.display_name.strip()
        if body.role is not None:
            u.role = body.role
        if body.active is not None:
            u.active = body.active
            if body.active:
                u.failed_logins, u.locked_until = 0, None
        session.commit()
        if body.password:
            try:
                auth.set_password(session, u, body.password)
            except auth.AuthError as e:
                raise HTTPException(422, str(e))
        if body.active is False or body.password or body.role is not None:
            # đổi quyền, mật khẩu hay khoá thì người đó phải đăng nhập lại
            if u.id != me.id:
                auth.end_user_sessions(session, u.id)
        return user_json(u)

    # ---------- Cài đặt chung ----------

    @app.get("/api/settings", dependencies=[U])
    def read_settings(session: Session = S):
        return {k: get_setting(session, k) for k in SETTINGS}

    @app.put("/api/settings", dependencies=[ADMIN])
    def write_settings(body: dict[str, Any], session: Session = S):
        for k, v in body.items():
            if k not in SETTINGS:
                raise HTTPException(422, f"không có cài đặt {k}")
            if type(v) is not type(SETTINGS[k]):
                raise HTTPException(422, f"giá trị của {k} không hợp lệ")
            row = session.get(Setting, k) or Setting(key=k)
            row.value = v
            session.add(row)
        session.commit()
        return {k: get_setting(session, k) for k in SETTINGS}

    # ---------- Khoá API và mô hình AI (chỉ Admin) ----------

    def ai_settings_json() -> dict:
        def hint(k: str) -> str:
            return f"…{k[-4:]}" if len(k) > 8 else "…"

        return {
            "providers": [
                {
                    "id": p,
                    "name": name,
                    "source": llm.key_source(p),  # "web", "env" hoặc None
                    "hint": hint(llm.api_key(p)) if llm.key_source(p) else None,
                    "env": list(llm.KEY_ENV[p]),
                    "models": llm.model_ids(p),
                    "models_web": bool(llm.CONFIG.get(f"models:{p}")),
                    "default_models": llm.MODELS_DEFAULT[p],
                }
                for p, name in llm.PROVIDERS.items()
            ],
            "default": llm.configured_default(),
            "default_web": bool(llm.CONFIG.get("default")),
            "effective": llm.default_model(),
            "available": aigen.model_options(),
        }

    def save_ai(session: Session, name: str, value: str | None) -> None:
        row = session.get(AiConfig, name)
        if value:
            if row is None:
                session.add(AiConfig(name=name, value=value))
            else:
                row.value = value
        elif row is not None:
            session.delete(row)

    @app.get("/api/settings/ai", dependencies=[ADMIN])
    def read_ai_settings():
        return ai_settings_json()

    @app.put("/api/settings/ai", dependencies=[ADMIN])
    def write_ai_settings(body: AiSettingsIn, session: Session = S):
        """Lưu khoá / danh sách mô hình của một hãng, hoặc mô hình mặc định. Chuỗi rỗng là xoá (về biến môi trường)."""
        if body.provider is not None:
            if body.provider not in llm.PROVIDERS:
                raise HTTPException(422, f"không có hãng {body.provider}")
            if body.key is not None:
                key = llm.clean_key(body.key)
                if body.key.strip() and len(key) < 8:
                    raise HTTPException(422, "khoá API không hợp lệ (quá ngắn)")
                save_ai(session, f"key:{body.provider}", key)
            if body.models is not None:
                ids = [m.strip() for m in body.models.replace("\n", ",").split(",") if m.strip()]
                bad = [m for m in ids if llm.provider_of(m) != body.provider]
                if bad:
                    raise HTTPException(422, f"mô hình {bad[0]} không phải của {llm.PROVIDERS[body.provider]}")
                save_ai(session, f"models:{body.provider}", ",".join(dict.fromkeys(ids)))
        if body.default is not None:
            d = body.default.strip()
            if d and d not in [m.id for m in llm.all_models()]:
                raise HTTPException(422, f"không có mô hình {d}")
            save_ai(session, "default", d)
        session.commit()
        llm.load_config({r.name: r.value for r in session.scalars(select(AiConfig))})
        return ai_settings_json()

    @app.post("/api/settings/ai/test", dependencies=[ADMIN])
    def test_ai(body: AiTestIn):
        """Gửi một câu rất ngắn để thử khoá và mô hình."""
        model = body.model or next(iter(llm.model_ids(body.provider or "claude")), "")
        if not llm.has_key(llm.provider_of(model)):
            raise HTTPException(422, f"chưa có khoá API của {llm.PROVIDERS[llm.provider_of(model)]}")
        try:
            text, usage = aigen.call_model("Bạn là trợ lý kiểm tra kết nối.", "Trả lời đúng một từ: OK", model)
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(422, f"thử {model} lỗi: {type(e).__name__}: {e}")
        return {"model": usage.get("model") or model, "reply": text.strip()[:200]}

    @app.get("/api/questions", dependencies=[STAFF])
    def list_questions(
        tag: str | None = None,
        level: Level | None = None,
        type: QuestionType | None = None,
        status: Status | None = None,
        q: str | None = None,
        source: str | None = None,
        group: str | None = None,
        mon: str | None = None,
        limit: int = 50,
        offset: int = 0,
        session: Session = S,
    ):
        stmt = bank.question_query(tag, level, type, status, q, source, group, mon)
        total = session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = list(session.scalars(stmt.order_by(Question.updated_at.desc(), Question.id.desc()).limit(limit).offset(offset)))
        groups = {r.variant_group for r in rows if r.variant_group}
        sizes = dict(session.execute(
            select(Question.variant_group, func.count()).where(Question.variant_group.in_(groups))
            .group_by(Question.variant_group)
        ).all()) if groups else {}
        labels = dict(session.execute(
            select(VariantGroup.code, VariantGroup.label).where(VariantGroup.code.in_(groups))
        ).all()) if groups else {}
        items = [{**question_json(r, full=False), "n_variants": sizes.get(r.variant_group, 1),
                  "variant_label": labels.get(r.variant_group)} for r in rows]
        return {"total": total, "items": items}

    @app.get("/api/questions/codes", dependencies=[STAFF])
    def question_codes(
        tag: str | None = None,
        level: Level | None = None,
        type: QuestionType | None = None,
        status: Status | None = None,
        q: str | None = None,
        source: str | None = None,
        group: str | None = None,
        mon: str | None = None,
        session: Session = S,
    ):
        """Mã mọi câu khớp bộ lọc (không phân trang), để chọn tất cả rồi sửa hàng loạt."""
        stmt = bank.question_query(tag, level, type, status, q, source, group, mon)
        return list(session.scalars(stmt.with_only_columns(Question.code).order_by(Question.code)))

    def passage_json(session: Session, code: str) -> dict:
        p = bank.get_passage(session, code)
        if p is None:
            raise HTTPException(404, f"không có đoạn văn {code}")
        members = bank.passage_members(session, code)
        return {"code": p.code, "instruction": p.instruction, "content": p.content,
                "source": serialize.passage_to_ex(p, members),
                "members": [question_json(q, full=True) for q in members]}

    @app.get("/api/passages/{code}", dependencies=[STAFF])
    def get_passage(code: str, session: Session = S):
        """Đoạn văn dùng chung và các câu của đoạn, kèm mã nguồn cả cụm để sửa."""
        return passage_json(session, code)

    @app.put("/api/passages/{code}")
    def save_passage(code: str, body: SaveIn, user: User = STAFF, session: Session = S):
        """Lưu cả cụm đoạn văn (sửa đoạn văn, sửa / thêm / bỏ câu). Câu mới vào nháp (admin chọn được)."""
        if body.status is not None and user.role != Role.ADMIN:
            raise HTTPException(403, "chỉ admin được duyệt câu")
        before = {q.code: question_to_ex(q) for q in bank.passage_members(session, code)}
        try:
            kept, removed = bank.save_passage(session, code, parse_text(body.source), body.status or Status.DRAFT)
        except bank.BankError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        if body.status is not None:
            for q in kept:
                q.status = body.status
            session.commit()
        changed = [q.code for q in kept if before.get(q.code) != question_to_ex(q)]
        if changed:
            log(session, user, changed, "sua", f"đoạn văn {code}")
        if removed:
            log(session, user, removed, "sua", f"tách khỏi đoạn văn {code}")
        return passage_json(session, code)

    @app.get("/api/questions/{code}", dependencies=[STAFF])
    def get_question(code: str, session: Session = S):
        q = bank.get_question(session, code)
        if q is None:
            raise HTTPException(404, f"không có câu {code}")
        return question_detail(session, q)

    def question_detail(session: Session, q: Question) -> dict:
        """Câu đầy đủ kèm nhóm biến thể (trang soạn câu cần các trường này cả sau khi lưu)."""
        members = bank.variant_members(session, q)
        g = bank.get_group(session, q.variant_group)
        return {**question_json(q), "n_variants": len(members),
                "variants": [{"code": m.code, "status": m.status.value} for m in members],
                "variant_label": g.label if g else None, "variant_origin": g.origin_code if g else None}

    def check_status(user: User, status: Status | None) -> None:
        if status == Status.APPROVED and user.role != Role.ADMIN:
            raise HTTPException(403, "chỉ admin được duyệt câu hỏi")

    @app.post("/api/questions", status_code=201)
    def create_question(body: SaveIn, user: User = STAFF, session: Session = S):
        check_status(user, body.status)
        pq = parse_one(body.source)
        try:
            q = bank.create_question(session, pq, status=body.status or Status.DRAFT)
        except bank.BankError as e:
            raise HTTPException(422, str(e))
        log(session, user, [q.code], "tao", "đã duyệt" if q.status == Status.APPROVED else None)
        return question_json(q)

    @app.put("/api/questions/{code}")
    def update_question(code: str, body: SaveIn, user: User = STAFF, session: Session = S):
        q = bank.get_question(session, code)
        if q is None:
            raise HTTPException(404, f"không có câu {code}")
        old_status = q.status
        if body.status is not None and body.status != old_status and user.role != Role.ADMIN:
            raise HTTPException(403, "chỉ admin được duyệt hoặc chuyển câu về nháp")
        before = question_to_ex(q)
        pq = parse_one(body.source)
        try:
            q = bank.update_question(session, code, pq)
            if question_to_ex(q) != before:
                q.check_note = None  # đã sửa: cảnh báo lúc sinh không còn đúng
            if body.status:
                q.status = body.status
                session.commit()
        except bank.BankError as e:
            raise HTTPException(422, str(e))
        after = question_to_ex(q)
        if after != before:
            log(session, user, [q.code], "sua", f"đổi mã từ {code}" if q.code != code else None, before)
        if q.status != old_status:
            log(session, user, [q.code], "duyet" if q.status == Status.APPROVED else "bo-duyet")
        return question_detail(session, q)

    @app.get("/api/questions/{code}/variant-params", dependencies=[STAFF])
    def variant_params(code: str, count: int = 5, session: Session = S):
        """Tham số để sinh biến thể (cùng dạng, khác số liệu) cho câu này."""
        try:
            return aigen.variant_params(session, code, count)
        except aigen.GenError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/variant-groups/{code}", dependencies=[STAFF])
    def get_variant_group(code: str, session: Session = S):
        g = bank.get_group(session, code)
        if g is None:
            raise HTTPException(404, f"không có nhóm {code}")
        return group_json(session, g, members=True)

    @app.put("/api/variant-groups/{code}", dependencies=[STAFF])
    def label_variant_group(code: str, body: GroupLabelIn, session: Session = S):
        """Sửa mô tả dạng bài của nhóm."""
        g = bank.get_group(session, code)
        if g is None:
            raise HTTPException(404, f"không có nhóm {code}")
        g.label = body.label.strip() or None
        session.commit()
        return group_json(session, g)

    @app.post("/api/variant-groups/merge")
    def merge_variant_group(body: MergeGroupIn, user: User = STAFF, session: Session = S):
        """Gộp các câu đã chọn thành một nhóm biến thể."""
        qs = [bank.get_question(session, c) for c in dict.fromkeys(body.codes)]
        missing = [c for c, q in zip(dict.fromkeys(body.codes), qs) if q is None]
        if missing:
            raise HTTPException(404, f"không có câu {', '.join(missing)}")
        try:
            g = bank.merge_group(session, qs, body.label)  # type: ignore[arg-type]
        except bank.GroupError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        session.commit()
        log(session, user, [q.code for q in qs], "nhom", f"gộp vào nhóm {g.code}")
        return group_json(session, g)

    @app.put("/api/questions/{code}/variant-group")
    def set_question_group(code: str, body: SetGroupIn, user: User = STAFF, session: Session = S):
        """Chuyển câu sang nhóm khác, hoặc tách khỏi nhóm (group = null)."""
        q = bank.get_question(session, code)
        if q is None:
            raise HTTPException(404, f"không có câu {code}")
        old = q.variant_group
        try:
            g = bank.set_group(session, q, (body.group or "").strip() or None)
        except bank.GroupError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        session.commit()
        log(session, user, [q.code], "nhom", f"chuyển sang nhóm {g.code}" if g else f"tách khỏi nhóm {old}")
        return {"code": q.code, "variant_group": q.variant_group}

    @app.post("/api/questions/group/{group}/approve")
    def approve_group(group: str, user: User = ADMIN, session: Session = S):
        """Duyệt mọi câu nháp của một nhóm biến thể, trừ câu còn cảnh báo lúc sinh (hình lỗi, đáp án tự
        kiểm không khớp): những câu đó phải mở ra sửa hoặc duyệt từng câu."""
        rows = list(session.scalars(select(Question).where(Question.variant_group == group,
                                                           Question.status == Status.DRAFT)
                                    .order_by(Question.code)))
        ok = [q for q in rows if not q.check_note]
        for q in ok:
            q.status = Status.APPROVED
        session.commit()
        if ok:
            log(session, user, [q.code for q in ok], "duyet", f"duyệt cả nhóm {group}")
        return {"approved": len(ok), "skipped": [q.code for q in rows if q.check_note]}

    @app.get("/api/questions/{code}/log", dependencies=[STAFF])
    def question_log(code: str, session: Session = S):
        rows = session.scalars(select(QuestionLog).where(QuestionLog.code == code)
                               .order_by(QuestionLog.at.desc(), QuestionLog.id.desc()))
        return [log_json(r) for r in rows]

    @app.get("/api/question-logs/{log_id}", dependencies=[STAFF])
    def question_log_entry(log_id: int, session: Session = S):
        r = session.get(QuestionLog, log_id)
        if r is None:
            raise HTTPException(404, f"không có mục nhật ký #{log_id}")
        return {**log_json(r), "before": r.before}

    @app.get("/api/question-logs", dependencies=[ADMIN])
    def question_logs(limit: int = 100, offset: int = 0, username: str | None = None, session: Session = S):
        stmt = select(QuestionLog)
        if username:
            stmt = stmt.where(QuestionLog.username == username)
        total = session.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = session.scalars(stmt.order_by(QuestionLog.at.desc(), QuestionLog.id.desc()).limit(limit).offset(offset))
        return {"total": total, "items": [log_json(r) for r in rows]}

    @app.delete("/api/questions/{code}", status_code=204)
    def delete_question(code: str, user: User = ADMIN, session: Session = S):
        q = bank.get_question(session, code)
        before = question_to_ex(q) if q is not None else None
        session.expire_all()  # bank.delete_question xoá gắn thẻ bằng SQL trực tiếp
        try:
            bank.delete_question(session, code)
        except bank.BankError as e:
            raise HTTPException(422, str(e))
        log(session, user, [code], "xoa", before=before)

    @app.post("/api/questions/bulk")
    def bulk(body: BulkIn, user: User = STAFF, session: Session = S):
        if body.status is not None and user.role != Role.ADMIN:
            raise HTTPException(403, "chỉ admin được duyệt hoặc chuyển câu về nháp")
        n = bank.bulk_update(session, body.codes, split_tag(body.add_tag), body.level, body.status,
                             split_tag(body.set_tag))
        parts = [f"thêm thẻ {body.add_tag}" if body.add_tag else None,
                 f"đặt thẻ {body.set_tag}" if body.set_tag else None,
                 f"mức độ {body.level.value}" if body.level else None,
                 ("duyệt" if body.status == Status.APPROVED else "chuyển về nháp") if body.status else None]
        log(session, user, body.codes, "hang-loat", ", ".join(p for p in parts if p) or None)
        return {"updated": n}

    @app.post("/api/questions/bulk-delete")
    def bulk_delete(body: CodesIn, user: User = ADMIN, session: Session = S):
        befores = {q.code: question_to_ex(q) for q in session.scalars(select(Question).where(Question.code.in_(body.codes)))}
        session.expire_all()
        n, kept = bank.bulk_delete(session, body.codes)
        for code, before in befores.items():
            if code not in kept:
                log(session, user, [code], "xoa", "xoá hàng loạt", before)
        return {"deleted": n, "kept": kept}

    @app.get("/api/template", dependencies=[STAFF])
    def template():
        return {"source": NEW_TEMPLATE}

    @app.post("/api/parse", dependencies=[STAFF])
    def parse(body: SourceIn):
        pqs = parse_text(body.source)
        return [parsed_json(pq, report=len(pqs) == 1) for pq in pqs]

    @app.get("/api/tags", dependencies=[U])
    def tags(khung: bool = False, session: Session = S):
        """Cây thẻ. `khung=1`: hiện đủ khung chương trình (cả chương, chủ đề, dạng chưa có câu nào)."""
        return bank.tag_tree_full(session, aigen.curriculum_order(),
                                  aigen.curriculum_skeleton() if khung else None)

    @app.post("/api/tags/move", dependencies=[ADMIN])
    def move_tag(body: MoveTagIn, session: Session = S):
        target = split_tag(body.target)
        if not target:
            raise HTTPException(422, "chưa nhập thẻ đích")
        try:
            return {"moved": bank.move_tag(session, body.source, target)}
        except bank.BankError as e:
            session.rollback()
            raise HTTPException(422, str(e))

    @app.get("/api/tags/moves", dependencies=[ADMIN])
    def tag_moves(session: Session = S):
        """Quy tắc chuyển thẻ từ khung cũ trong khung chương trình, kèm số câu còn ở thẻ nguồn."""
        return [{**r, "count": bank.count_in_tag(session, r["from"])} for r in aigen.load_tag_moves()]

    @app.post("/api/tags/moves/apply", dependencies=[ADMIN])
    def apply_tag_moves(session: Session = S):
        moved = 0
        for r in aigen.load_tag_moves():
            moved += bank.move_tag(session, r["from"], split_tag(r["to"]) or [])
        return {"moved": moved}

    def split_summary(changes: list[dict]) -> list[dict]:
        rows: dict[tuple, dict] = {}
        for c in changes:
            key = (tuple(c["before"]), tuple(c["after"]))
            r = rows.setdefault(key, {"before": c["before"], "after": c["after"], "codes": []})
            r["codes"].append(c["code"])
        return sorted(rows.values(), key=lambda r: -len(r["codes"]))

    @app.get("/api/tags/split", dependencies=[ADMIN])
    def split_tags_preview(session: Session = S):
        """Câu có thẻ bị tách nhầm ở dấu phẩy trong tên chủ đề (import bằng bản cũ) và thẻ sau khi ghép lại."""
        return split_summary(bank.repair_split_tags(session, dry_run=True))

    @app.post("/api/tags/split/repair", dependencies=[ADMIN])
    def split_tags_repair(session: Session = S):
        return {"fixed": len(bank.repair_split_tags(session))}

    @app.get("/api/subjects", dependencies=[U])
    def list_subjects():
        """Các môn học và gốc thẻ (slug lớp / học phần) của từng môn, để giao diện lọc theo môn."""
        r = subjects.roots()
        return [{"ten": m, "roots": r.get(m, [])} for m in subjects.SUBJECTS]

    @app.get("/api/overview", dependencies=[STAFF])
    def bank_overview(session: Session = S):
        """Ngân hàng theo chủ đề: số câu theo mức độ, câu nháp, lý thuyết, chuyên đề của từng chủ đề / dạng bài."""
        return overview.overview(session)

    @app.get("/api/stats", dependencies=[STAFF])
    def stats(session: Session = S):
        by_level = dict(session.execute(select(Question.level, func.count()).group_by(Question.level)).all())
        by_status = dict(session.execute(select(Question.status, func.count()).group_by(Question.status)).all())
        return {
            "total": sum(by_status.values()),
            "by_level": {(k.value if k else "none"): v for k, v in by_level.items()},
            "by_status": {k.value: v for k, v in by_status.items()},
        }

    @app.post("/api/import/preview", dependencies=[STAFF])
    def import_preview(body: SourceIn, session: Session = S):
        items = bank.preview_import(session, parse_text(body.source))
        return [
            {"index": it.index, "state": it.state, "duplicate_of": it.duplicate_of, **parsed_json(it.parsed)}
            for it in items
        ]

    @app.post("/api/import/commit")
    def import_commit(body: ImportIn, user: User = STAFF, session: Session = S):
        # câu do tài khoản Soạn đề import luôn vào nháp, chờ admin duyệt
        status = body.status if user.role == Role.ADMIN else Status.DRAFT
        report = bank.import_questions(
            session,
            parse_text(body.source),
            source=body.filename,
            status=status,
            only=set(body.only) if body.only is not None else None,
            extra_tag=split_tag(body.extra_tag),
            default_level=body.default_level,
        )
        log(session, user, report.added, "import", body.filename)
        return {"added": report.added, "duplicates": len(report.duplicates), "failed": len(report.failed)}

    @app.post("/api/preview/pdf", dependencies=[STAFF])
    def preview_pdf(body: SourceIn):
        """Biên dịch thử một câu (kèm lời giải) ra PDF để xem đúng như khi in."""
        if not latex_available():
            raise HTTPException(503, "máy chủ chưa cài XeLaTeX")
        pq = parse_one(body.source)
        if pq.errors:
            raise HTTPException(422, "; ".join(pq.errors))
        item = {
            "code": pq.code or "MOI",
            "type": pq.type.value,
            "stem": pq.stem,
            "choices": [{"content": c.content, "correct": c.is_correct} for c in pq.choices],
            "short_answer": pq.short_answer,
            "solution": pq.solution,
        }
        if pq.params:  # câu tham số: in một bộ số ngẫu nhiên
            try:
                inst = params.instantiate(pq.type, pq.params, pq.stem,
                                          [(c.content, c.is_correct, c.pinned) for c in pq.choices],
                                          pq.short_answer, pq.solution, random.Random())
            except params.ParamError as e:
                raise HTTPException(422, f"câu tham số: {e}") from e
            item.update(stem=inst.stem, short_answer=inst.short_answer, solution=inst.solution,
                        choices=[{"content": c, "correct": ok} for c, ok, _ in inst.choices])
        data = {
            "title": "Xem trước câu hỏi",
            "date": "",
            "duration": None,
            "code": item["code"],
            "sections": [{"name": "", "type": pq.type.value, "points": None, "questions": [item]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            render.copy_style(folder)
            tex = folder / "xemtruoc.tex"
            tex.write_text(render.render_exam(data, solutions=True), encoding="utf-8")
            result = compile_tex(tex)
            if not result.ok:
                raise HTTPException(422, f"Lỗi LaTeX: {result.error}")
            return Response(result.pdf.read_bytes(), media_type="application/pdf")

    # ---------- Hình vẽ ----------

    def figure_in_use(session: Session, user: User, code: str) -> bool:
        """Hình có trong một câu của ngân hàng hoặc trong bài làm của học viên này không
        (so sánh bỏ qua khác biệt khoảng trắng)."""
        want = " ".join(code.split())

        def has(text: str) -> bool:
            return want in " ".join(text.split())

        mark = "tikzpicture"
        for stem, sol in session.execute(select(Question.stem_latex, Question.solution_latex).where(
                Question.stem_latex.contains(mark) | Question.solution_latex.contains(mark))):
            if has(stem) or has(sol or ""):
                return True
        if any(has(t) for t in session.scalars(select(Choice.content_latex).where(Choice.content_latex.contains(mark)))):
            return True

        def mentions(v) -> bool:
            if isinstance(v, str):
                return mark in v and has(v)
            if isinstance(v, dict):
                return any(mentions(x) for x in v.values())
            if isinstance(v, list):
                return any(mentions(x) for x in v)
            return False

        return any(mentions(a.data) for a in session.scalars(select(Attempt).where(Attempt.user_id == user.id)))

    @app.post("/api/figures")
    def figure(body: FigureIn, user: User = U, session: Session = S):
        """Biên dịch một hình TikZ ra SVG (lưu lại, lần sau lấy ngay). Học viên chỉ được tạo ảnh
        cho hình có sẵn trong câu hỏi hoặc bài làm, không biên dịch mã tuỳ ý."""
        code = body.code.strip()
        fid = figures.figure_id(code)
        hit = figures.cached(fid)
        if hit is None and user.role == Role.STUDENT and not figure_in_use(session, user, code):
            raise HTTPException(403, "hình không thuộc câu hỏi nào")
        f = hit or figures.render(code)
        return {"id": f.id, "ok": f.ok, "error": f.error}

    @app.get("/api/figures/{fid}.svg", dependencies=[U])
    def figure_svg(fid: str):
        if not figures.ID_RE.match(fid) or not figures.svg_path(fid).exists():
            raise HTTPException(404, "không có hình này")
        return FileResponse(figures.svg_path(fid), media_type="image/svg+xml",
                            headers={"Cache-Control": "private, max-age=31536000, immutable"})

    # ---------- Đề thi ----------

    @app.get("/api/exams/pick-counts", dependencies=[STAFF])
    def pick_counts(type: QuestionType | None = None, session: Session = S):
        """Số câu đã duyệt theo mức độ cho mọi chủ đề / dạng (hộp "Chọn nhiều chủ đề / dạng" ở ghép đề)."""
        return bank.level_counts(session, type)

    @app.post("/api/exams/availability", dependencies=[STAFF])
    def availability(body: AvailabilityIn, session: Session = S):
        """Số câu đã duyệt hiện có cho từng dòng ma trận (kèm số câu chưa từng dùng trong đề hay lượt
        luyện nào), và các mã câu chọn tay không dùng được."""
        usage = generator.usage_counts(session)
        out = []
        for sec in body.sections:
            rows, unused = [], []
            for p in sec.pick:
                if p.passages:
                    # dòng lấy đoạn văn: đếm số đoạn còn dùng được
                    units = generator.passage_units(session, p.tag, sec.type, mon=None if p.tag else body.mon)
                    rows.append(len(units))
                    unused.append(sum(1 for u in units if not any(usage.get(q.code) for q in u)))
                    continue
                pool = bank.find_questions(session, tag=p.tag, level=p.level, type=sec.type, approved_only=True,
                                           mon=None if p.tag else body.mon)
                rows.append(len(pool))
                unused.append(sum(1 for q in pool if not usage.get(q.code)))
            problems = []
            for code in sec.ids:
                q = bank.get_question(session, code)
                if q is None:
                    problems.append(f"không có câu {code}")
                elif q.type != sec.type:
                    problems.append(f"câu {code} không đúng loại của phần này")
            out.append({"rows": rows, "unused": unused, "problems": problems})
        return {"sections": out}

    # ---------- Khung đề ----------

    @app.get("/api/exam-templates", dependencies=[STAFF])
    def list_templates(session: Session = S):
        return [template_json(t) for t in session.scalars(select(ExamTemplate).order_by(ExamTemplate.name))]

    def save_template(session: Session, t: ExamTemplate, body: TemplateIn) -> dict:
        name = body.name.strip()
        other = session.scalar(select(ExamTemplate).where(ExamTemplate.name == name))
        if other is not None and other.id != t.id:
            raise HTTPException(409, f"đã có khung đề tên \"{name}\"")
        t.name, t.description, t.config = name, body.description.strip(), template_config(body)
        session.add(t)
        session.commit()
        return template_json(t)

    @app.post("/api/exam-templates", status_code=201, dependencies=[STAFF])
    def create_template(body: TemplateIn, session: Session = S):
        return save_template(session, ExamTemplate(), body)

    def load_template(session: Session, template_id: int) -> ExamTemplate:
        t = session.get(ExamTemplate, template_id)
        if t is None:
            raise HTTPException(404, f"không có khung đề #{template_id}")
        return t

    @app.put("/api/exam-templates/{template_id}", dependencies=[STAFF])
    def update_template(template_id: int, body: TemplateIn, session: Session = S):
        return save_template(session, load_template(session, template_id), body)

    @app.delete("/api/exam-templates/{template_id}", status_code=204, dependencies=[ADMIN])
    def delete_template(template_id: int, session: Session = S):
        session.delete(load_template(session, template_id))
        session.commit()

    def request_of(session: Session, user: User, exam_id: int) -> AnswerRequest | None:
        return session.scalar(select(AnswerRequest).where(AnswerRequest.user_id == user.id,
                                                          AnswerRequest.exam_id == exam_id))

    def exam_open(session: Session, user: User, exam: Exam) -> bool:
        """Học viên làm được đề đã mở chung, hoặc đề được giao làm bài tập về nhà ở lớp của mình."""
        return is_staff(user) or bool(exam.published) or exam.id in classes.homework_exam_ids(session, user.id)

    def can_download(session: Session, user: User, exam: Exam, kind: str) -> bool:
        """Soạn đề và admin tải mọi file; học viên tải file đề của đề đã mở, còn đáp án và lời giải
        thì cần admin đồng ý yêu cầu."""
        if is_staff(user):
            return True
        if not exam_open(session, user, exam):
            return False
        if kind == "de":
            return True
        if kind == "chua":  # bản chữa đề của giáo viên
            return False
        r = request_of(session, user, exam.id)
        return r is not None and r.status == "approved"

    def student_exam_json(session: Session, user: User, exam: Exam) -> dict:
        data = exam_json(exam)
        r = request_of(session, user, exam.id)
        data["request"] = {"status": r.status, "note": r.note} if r else None
        data["files"] = [build_json(exam.id, b) for b in exam.builds if can_download(session, user, exam, b.kind)]
        return data

    @app.get("/api/exams")
    def list_exams(user: User = U, session: Session = S):
        stmt = select(Exam).order_by(Exam.created_at.desc(), Exam.id.desc())
        by_id = {f.id: f for f in folders.all_folders(session, "de")}
        if not is_staff(user):
            hw = classes.homework_exam_ids(session, user.id)
            cond = Exam.published.is_(True) | Exam.id.in_(hw) if hw else Exam.published.is_(True)
            out = [student_exam_json(session, user, e) for e in session.scalars(stmt.where(cond))]
        else:
            out = [exam_json(e) for e in session.scalars(stmt)]
        for e in out:
            e["folder"] = folders.path_names(by_id, e["folder_id"])
        return out

    @app.post("/api/exams", status_code=201, dependencies=[STAFF])
    def create_exam(body: ExamIn, session: Session = S):
        try:
            folders.get(session, body.folder_id, "de")
            exam = generator.build_exam(session, exam_spec(body))
            if body.folder_id is not None:
                folders.move_item(session, "de", exam, body.folder_id)
                session.commit()
        except (generator.SpecError, folders.FolderError) as e:
            session.rollback()
            raise HTTPException(422, str(e))
        builds.queue_builds(session, exam)
        return exam_json(exam, full=True)

    # ---------- Thư mục (kho đề, chuyên đề) ----------

    def load_folder(session: Session, folder_id: int) -> Folder:
        f = session.get(Folder, folder_id)
        if f is None:
            raise HTTPException(404, f"không có thư mục #{folder_id}")
        return f

    def folder_call(session: Session, fn, *args, **kw):
        try:
            out = fn(*args, **kw)
        except folders.FolderError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        session.commit()
        return out

    @app.get("/api/folders", dependencies=[STAFF])
    def list_folders(kind: Literal["de", "chuyende"] = "de", mon: str | None = None, session: Session = S):
        return folders.tree_json(session, kind, mon)

    @app.post("/api/folders", status_code=201, dependencies=[STAFF])
    def create_folder(body: FolderIn, session: Session = S):
        f = folder_call(session, folders.create, session, body.kind, body.mon, body.name, body.parent_id)
        return {"id": f.id, "name": f.name, "parent_id": f.parent_id}

    @app.post("/api/folders/quick", dependencies=[STAFF])
    def quick_folders(body: FolderQuickIn, session: Session = S):
        made = folder_call(session, folders.quick, session, body.kind, body.mon)
        return {"created": [f.name for f in made]}

    @app.put("/api/folders/items", dependencies=[STAFF])
    def move_many(body: MoveManyIn, session: Session = S):
        n = folder_call(session, folders.move_items, session, body.kind, body.ids, body.folder_id)
        return {"moved": n, "folder_id": body.folder_id}

    @app.put("/api/folders/{folder_id}", dependencies=[STAFF])
    def update_folder(folder_id: int, body: FolderUpdateIn, session: Session = S):
        f = load_folder(session, folder_id)
        parent = body.parent_id if "parent_id" in body.model_fields_set else False
        folder_call(session, folders.update_folder, session, f, body.name, parent)
        return {"id": f.id, "name": f.name, "parent_id": f.parent_id}

    @app.delete("/api/folders/{folder_id}", dependencies=[STAFF])
    def delete_folder(folder_id: int, session: Session = S):
        return folder_call(session, folders.delete, session, load_folder(session, folder_id))

    @app.put("/api/exams/{exam_id}/folder", dependencies=[STAFF])
    def move_exam(exam_id: int, body: MoveIn, session: Session = S):
        exam = load_exam(session, exam_id)
        folder_call(session, folders.move_item, session, "de", exam, body.folder_id)
        return {"id": exam.id, "folder_id": exam.folder_id}

    def load_exam(session: Session, exam_id: int) -> Exam:
        exam = session.get(Exam, exam_id)
        if exam is None:
            raise HTTPException(404, f"không có đề #{exam_id}")
        return exam

    @app.get("/api/exams/{exam_id}")
    def get_exam(exam_id: int, user: User = U, session: Session = S):
        exam = load_exam(session, exam_id)
        if is_staff(user):
            return exam_json(exam, full=True)
        if not exam_open(session, user, exam):
            raise HTTPException(404, f"không có đề #{exam_id}")
        return student_exam_json(session, user, exam)

    @app.post("/api/exams/publish-many", dependencies=[STAFF])
    def publish_many(body: PublishManyIn, session: Session = S):
        """Mở / đóng nhiều đề cho học viên một lượt. Mã đề không tồn tại thì báo lỗi, không đổi gì."""
        ids = list(dict.fromkeys(body.ids))
        exams = session.scalars(select(Exam).where(Exam.id.in_(ids))).all()
        missing = set(ids) - {e.id for e in exams}
        if missing:
            raise HTTPException(404, f"không có đề #{min(missing)}")
        for e in exams:
            e.published = body.published
        session.commit()
        return {"ids": ids, "published": body.published}

    @app.put("/api/exams/{exam_id}/published", dependencies=[STAFF])
    def publish_exam(exam_id: int, body: PublishIn, session: Session = S):
        exam = load_exam(session, exam_id)
        exam.published = body.published
        session.commit()
        return exam_json(exam)

    @app.put("/api/exams/{exam_id}/chua", dependencies=[STAFF])
    def set_exam_space(exam_id: int, body: SpaceIn, session: Session = S):
        """Bản chữa đề: đề có thêm dòng kẻ chấm sau mỗi câu, một PDF riêng mỗi mã đề. `size` null thì bỏ."""
        exam = load_exam(session, exam_id)
        if body.size is not None and render.space_heights(body.size) is None:
            raise HTTPException(422, "mức khoảng trắng phải là it, vua hoặc nhieu")
        exam.config = {**(exam.config or {}), "chua": body.size}
        session.commit()
        builds.queue_builds(session, exam)
        return exam_json(exam, full=True)

    @app.put("/api/exams/{exam_id}/vary", dependencies=[STAFF])
    def set_vary(exam_id: int, body: VaryIn, session: Session = S):
        exam = load_exam(session, exam_id)
        exam.vary = body.vary
        session.commit()
        return exam_json(exam)

    @app.post("/api/exams/{exam_id}/answer-request", status_code=201)
    def request_answers(exam_id: int, user: User = need(Role.STUDENT), session: Session = S):
        exam = load_exam(session, exam_id)
        if not exam_open(session, user, exam):
            raise HTTPException(404, f"không có đề #{exam_id}")
        r = request_of(session, user, exam_id)
        if r is not None and r.status == "approved":
            raise HTTPException(409, "yêu cầu đã được đồng ý")
        r = r or AnswerRequest(user_id=user.id, exam_id=exam_id)
        r.status, r.note, r.created_at, r.decided_at, r.decided_by = "pending", None, datetime.now(), None, None
        session.add(r)
        session.commit()
        return student_exam_json(session, user, exam)

    @app.get("/api/answer-requests")
    def list_requests(status: str | None = None, user: User = U, session: Session = S):
        stmt = select(AnswerRequest).order_by(AnswerRequest.created_at.desc())
        if user.role != Role.ADMIN:
            stmt = stmt.where(AnswerRequest.user_id == user.id)
        if status:
            stmt = stmt.where(AnswerRequest.status == status)
        out = []
        for r in session.scalars(stmt):
            u, e = session.get(User, r.user_id), session.get(Exam, r.exam_id)
            out.append({
                "id": r.id, "status": r.status, "note": r.note,
                "created_at": r.created_at.isoformat(timespec="seconds"),
                "decided_at": r.decided_at.isoformat(timespec="seconds") if r.decided_at else None,
                "decided_by": r.decided_by,
                "user": {"id": u.id, "username": u.username, "display_name": u.display_name} if u else None,
                "exam": {"id": e.id, "title": e.title} if e else None,
            })
        return out

    @app.put("/api/answer-requests/{request_id}")
    def decide_request(request_id: int, body: DecisionIn, user: User = ADMIN, session: Session = S):
        r = session.get(AnswerRequest, request_id)
        if r is None:
            raise HTTPException(404, f"không có yêu cầu #{request_id}")
        r.status, r.note = body.status, (body.note or "").strip() or None
        r.decided_at, r.decided_by = datetime.now(), user.username
        session.commit()
        return {"id": r.id, "status": r.status}

    @app.post("/api/exams/{exam_id}/rebuild", dependencies=[STAFF])
    def rebuild_exam(exam_id: int, session: Session = S):
        exam = load_exam(session, exam_id)
        builds.queue_builds(session, exam)
        return exam_json(exam, full=True)

    @app.delete("/api/exams/{exam_id}", status_code=204, dependencies=[ADMIN])
    def delete_exam(exam_id: int, session: Session = S):
        exam = load_exam(session, exam_id)
        for r in session.scalars(select(AnswerRequest).where(AnswerRequest.exam_id == exam_id)):
            session.delete(r)
        # Lượt luyện giữ bản chụp đề riêng nên vẫn còn sau khi xoá đề
        for a in session.scalars(select(Attempt).where(Attempt.exam_id == exam_id)):
            a.exam_id = None
        session.delete(exam)
        session.commit()
        shutil.rmtree(builds.files_dir() / "exams" / str(exam_id), ignore_errors=True)

    def download_name(exam: Exam, name: str, ext: str) -> str:
        from .parser import slugify

        return f"{slugify(exam.title)}-{name}.{ext}"

    @app.get("/api/exams/{exam_id}/files/{name}.pdf")
    def download_pdf(exam_id: int, name: str, user: User = U, session: Session = S):
        exam = load_exam(session, exam_id)
        b = next((b for b in exam.builds if b.name == name and b.status == BuildStatus.DONE), None)
        if b is not None and not can_download(session, user, exam, b.kind):
            raise HTTPException(403, "chưa được tải file này")
        if b is None or not b.pdf_path or not Path(b.pdf_path).exists():
            raise HTTPException(404, "file chưa có")
        return FileResponse(b.pdf_path, media_type="application/pdf", filename=download_name(exam, name, "pdf"))

    @app.get("/api/exams/{exam_id}/files.zip", dependencies=[STAFF])
    def download_zip(exam_id: int, session: Session = S):
        exam = load_exam(session, exam_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for b in exam.builds:
                if b.status == BuildStatus.DONE and b.pdf_path and Path(b.pdf_path).exists():
                    z.write(b.pdf_path, f"{b.name}.pdf")
        headers = {"Content-Disposition": f'attachment; filename="{download_name(exam, "tat-ca", "zip")}"'}
        return Response(buf.getvalue(), media_type="application/zip", headers=headers)

    # ---------- Luyện đề ----------

    def load_attempt(session: Session, attempt_id: int, user: User, write: bool = False) -> Attempt:
        """Lượt luyện của chính mình; admin xem được lượt của mọi người nhưng không làm thay."""
        a = session.get(Attempt, attempt_id)
        if a is None or (a.user_id != user.id and (write or user.role != Role.ADMIN)):
            raise HTTPException(404, f"không có lượt luyện #{attempt_id}")
        return a

    def check_quick(session: Session, user: User) -> None:
        if not is_staff(user) and not get_setting(session, "student_quick"):
            raise HTTPException(403, "luyện nhanh từ ngân hàng chưa mở cho học viên")

    @app.post("/api/attempts", status_code=201)
    def start_attempt(body: AttemptIn, user: User = U, session: Session = S):
        try:
            if body.exam_id is not None:
                exam = load_exam(session, body.exam_id)
                if not exam_open(session, user, exam):
                    raise HTTPException(404, f"không có đề #{body.exam_id}")
                a = practice.start_from_exam(session, exam, body.variant, body.timed, user.id)
            elif body.retry_of is not None:
                check_quick(session, user)
                spec = practice.retry_spec(load_attempt(session, body.retry_of, user, write=True), session, user.id)
                a = practice.start_quick(session, spec, user_id=user.id)
            elif body.quick is not None:
                check_quick(session, user)
                qk = body.quick
                counts = {"mcq": qk.mcq, "tf": qk.tf, "short": qk.short, "essay": qk.essay}
                spec = practice.quick_spec(qk.title, qk.tag, qk.level.value if qk.level else None, counts)
                if qk.mon and not qk.tag:
                    spec["mon"] = subjects.normalize(qk.mon)
                a = practice.start_quick(session, spec, qk.duration, user.id)
            else:
                raise HTTPException(422, "cần exam_id, quick hoặc retry_of")
        except practice.PracticeError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        a.user_id = user.id
        session.commit()
        return attempt_json(a, full=True)

    @app.get("/api/attempts")
    def list_attempts(exam_id: int | None = None, all: bool = False, user_id: int | None = None,
                      user: User = U, session: Session = S):
        """Lượt luyện của mình; admin thêm `all=true` (hoặc `user_id`) để xem của người khác."""
        q = select(Attempt).order_by(Attempt.started_at.desc(), Attempt.id.desc())
        if user.role == Role.ADMIN and (all or user_id is not None):
            if user_id is not None:
                q = q.where(Attempt.user_id == user_id)
        else:
            q = q.where(Attempt.user_id == user.id)
        if exam_id is not None:
            q = q.where(Attempt.exam_id == exam_id)
        names = {u.id: u.display_name for u in session.scalars(select(User))}
        return [{**attempt_json(a), "user_name": names.get(a.user_id)} for a in session.scalars(q)]

    @app.get("/api/attempts/stats")
    def attempt_stats(user_id: int | None = None, user: User = U, session: Session = S):
        if user_id is not None and user_id != user.id and user.role != Role.ADMIN:
            raise HTTPException(403, "tài khoản của bạn không có quyền này")
        return practice.stats(session, user_id=user_id if user_id is not None else user.id)

    @app.get("/api/attempts/{attempt_id}")
    def get_attempt(attempt_id: int, user: User = U, session: Session = S):
        a = load_attempt(session, attempt_id, user)
        owner = session.get(User, a.user_id) if a.user_id else None
        data = {**attempt_json(a, full=True), "user_name": owner.display_name if owner else None}
        if a.submitted_at is not None:  # xem lại bài: câu nào có lý thuyết thì có nút "Xem lý thuyết"
            codes = [q["code"] for sec in a.data["sections"] for q in sec["questions"]]
            data["theory_links"] = theory.question_links(session, codes)
        return data

    @app.put("/api/attempts/{attempt_id}/answers", status_code=204)
    def save_answers(attempt_id: int, body: AnswersIn, user: User = U, session: Session = S):
        try:
            practice.save_answers(session, load_attempt(session, attempt_id, user, write=True), body.answers)
        except practice.PracticeError as e:
            raise HTTPException(409, str(e))

    @app.post("/api/attempts/{attempt_id}/submit")
    def submit_attempt(attempt_id: int, body: AnswersIn | None = None, user: User = U, session: Session = S):
        a = load_attempt(session, attempt_id, user, write=True)
        try:
            practice.submit(session, a, body.answers if body else None)
        except practice.PracticeError as e:
            raise HTTPException(409, str(e))
        return attempt_json(a, full=True)

    @app.delete("/api/attempts/{attempt_id}", status_code=204)
    def delete_attempt(attempt_id: int, user: User = STAFF, session: Session = S):
        # admin xoá được mọi lượt, Soạn đề chỉ lượt của mình, học viên không xoá
        session.delete(load_attempt(session, attempt_id, user, write=user.role != Role.ADMIN))
        session.commit()

    # ---------- Lý thuyết ----------

    def theory_topic(path: str) -> dict:
        t = theory.find_topic(path)
        if t is None:
            raise HTTPException(404, f"không có chủ đề {path} trong khung chương trình")
        return t

    @app.get("/api/theory/topics")
    def theory_topics(user: User = U, session: Session = S):
        """Khung chương trình theo lớp, mỗi chủ đề kèm số khối lý thuyết đã duyệt / nháp."""
        student = user.role == Role.STUDENT
        counts = theory.counts(session)
        grades = []
        for g in aigen.load_curriculum():
            items = []
            for t in g["chu_de"]:
                if t.get("label"):
                    continue
                c = counts.get(t["path"], {"approved": 0, "draft": 0})
                if student and not c["approved"]:
                    continue
                items.append({"path": t["path"], "ten": t["ten"], "chuong": t["chuong"], "n_dang": len(t["dang"]),
                              "approved": c["approved"], "draft": 0 if student else c["draft"]})
            if items:
                grades.append({"ten": g["ten"], "slug": g["slug"], "bac": g["bac"], "mon": g["mon"], "topics": items})
        return {"grades": grades, "kinds": theory.KINDS}

    @app.get("/api/theory/topic")
    def theory_get(path: str, user: User = U, session: Session = S):
        t = theory_topic(path)
        student = user.role == Role.STUDENT
        blocks = theory.topic_blocks(session, t["path"], approved_only=student)
        refs = theory_refs(session, blocks, approved_only=student)
        data = {"topic": theory_topic_json(t), "kinds": theory.KINDS,
                "blocks": [theory_block_json(b, refs) for b in blocks if not (student and b.ref_code
                                                                              and b.ref_code not in refs)]}
        if not student:
            data["source"] = theory.to_source(blocks)
            logs = session.scalars(select(TheoryLog).where(TheoryLog.topic_path == t["path"])
                                   .order_by(TheoryLog.id.desc()).limit(30))
            data["logs"] = [{"id": lg.id, "username": lg.username, "action": lg.action, "detail": lg.detail,
                             "at": lg.at.isoformat(timespec="seconds"), "has_before": bool(lg.before)} for lg in logs]
        return data

    @app.get("/api/theory/logs/{log_id}", dependencies=[STAFF])
    def theory_log(log_id: int, session: Session = S):
        lg = session.get(TheoryLog, log_id)
        if lg is None:
            raise HTTPException(404, "không có bản ghi này")
        return {"id": lg.id, "path": lg.topic_path, "before": lg.before or ""}

    @app.post("/api/theory/parse", dependencies=[STAFF])
    def theory_parse(body: TheoryParseIn, session: Session = S):
        default = theory_topic(body.path) if body.path else None
        return theory_parsed_json(session, theory.parse(body.source, default))

    @app.put("/api/theory/topic")
    def theory_save(body: TheorySaveIn, user: User = STAFF, session: Session = S):
        if body.approve and user.role != Role.ADMIN:
            raise HTTPException(403, "chỉ admin được duyệt lý thuyết")
        t = theory_topic(body.path)
        parsed = theory.parse(body.source, t)
        if parsed.errors:
            ln, msg = parsed.errors[0]
            raise HTTPException(422, f"dòng {ln}: {msg}")
        other = [sec for sec in parsed.sections if sec.topic["path"] != t["path"]]
        if other:
            raise HTTPException(422, f"trang này chỉ soạn chủ đề {t['ten']}; bỏ dòng % @chude: "
                                     f"{' / '.join(other[0].topic['names'])} hoặc dùng trang Import")
        blocks = parsed.sections[0].blocks if parsed.sections else []
        result = theory.save_topic(session, t, blocks, approve=body.approve, username=user.username)
        return {**result, **theory_get(t["path"], user, session)}

    @app.post("/api/theory/topic/approve", dependencies=[ADMIN])
    def theory_approve(body: TheoryPathIn, user: User = U, session: Session = S):
        t = theory_topic(body.path)
        return {"approved": theory.approve_topic(session, t["path"], user.username)}

    @app.post("/api/theory/import/preview", dependencies=[STAFF])
    def theory_import_preview(body: TheoryParseIn, session: Session = S):
        default = theory_topic(body.path) if body.path else None
        data = theory_parsed_json(session, theory.parse(body.source, default))
        counts = theory.counts(session)
        for sec in data["sections"]:
            c = counts.get(sec["topic"]["path"], {"approved": 0, "draft": 0})
            sec["existing"] = c["approved"] + c["draft"]
        return data

    @app.post("/api/theory/import/commit")
    def theory_import_commit(body: TheoryImportIn, user: User = STAFF, session: Session = S):
        if body.approve and user.role != Role.ADMIN:
            raise HTTPException(403, "chỉ admin được duyệt lý thuyết")
        default = theory_topic(body.path) if body.path else None
        parsed = theory.parse(body.source, default)
        if parsed.errors:
            ln, msg = parsed.errors[0]
            raise HTTPException(422, f"dòng {ln}: {msg}")
        topics = []
        for sec in parsed.sections:
            if body.only is not None and sec.topic["path"] not in body.only:
                continue
            r = theory.save_topic(session, sec.topic, sec.blocks, approve=body.approve, username=user.username,
                                  source=body.filename or "import", append=body.mode == "append", action="import")
            topics.append({"path": sec.topic["path"], "ten": sec.topic["ten"], **r})
        return {"topics": topics}

    # ---------- Chuyên đề (lý thuyết + bài tập, xuất PDF) ----------

    def doc_json(doc: TopicDoc, full: bool = False) -> dict:
        data = doc.data or {}
        out = {"id": doc.id, "title": doc.title, "username": doc.username,
               "created_at": doc.created_at.isoformat(timespec="seconds"), "status": doc.status.value,
               "error": doc.error, "error_question": doc.error_question, "count": data.get("count", 0),
               "topics": [t["ten"] for t in data.get("topics", [])],
               "mon": subjects.of_paths([p.get("path") for p in (doc.config or {}).get("parts", [])]),
               "folder_id": doc.folder_id,
               "finished_at": doc.finished_at.isoformat(timespec="seconds") if doc.finished_at else None}
        if full:
            out.update(config=doc.config, notes=data.get("notes", []), outline=[
                {"ten": t["ten"], "path": t["path"], "general": len(t["general"]), "mixed": [q["code"] for q in t["mixed"]],
                 "dang": [{"name": d["name"], "theory": len(d["theory"]),
                           "exercises": [{"code": q["code"], "level": q["level"], "number": q["number"]}
                                         for q in d["exercises"]]} for d in t["dang"]]}
                for t in data.get("topics", [])])
        return out

    def load_doc(session: Session, doc_id: int) -> TopicDoc:
        doc = session.get(TopicDoc, doc_id)
        if doc is None:
            raise HTTPException(404, f"không có chuyên đề #{doc_id}")
        return doc

    @app.post("/api/topic-docs/availability", dependencies=[STAFF])
    def topic_doc_availability(body: TopicDocIn, session: Session = S):
        try:
            return chuyende.availability(session, body.model_dump())
        except chuyende.DocError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/topic-docs", dependencies=[STAFF])
    def topic_doc_list(session: Session = S):
        return [doc_json(d) for d in session.scalars(select(TopicDoc).order_by(TopicDoc.id.desc()))]

    @app.post("/api/topic-docs", status_code=201)
    def topic_doc_create(body: TopicDocIn, user: User = STAFF, session: Session = S):
        try:
            folders.get(session, body.folder_id, "chuyende")
            doc = chuyende.create(session, body.model_dump(), user.username)
            if body.folder_id is not None:
                folders.move_item(session, "chuyende", doc, body.folder_id)
                session.commit()
        except (chuyende.DocError, folders.FolderError) as e:
            session.rollback()
            raise HTTPException(422, str(e))
        return doc_json(doc, full=True)

    @app.put("/api/topic-docs/{doc_id}/folder", dependencies=[STAFF])
    def move_doc(doc_id: int, body: MoveIn, session: Session = S):
        doc = load_doc(session, doc_id)
        folder_call(session, folders.move_item, session, "chuyende", doc, body.folder_id)
        return {"id": doc.id, "folder_id": doc.folder_id}

    @app.get("/api/topic-docs/{doc_id}", dependencies=[STAFF])
    def topic_doc_get(doc_id: int, session: Session = S):
        return doc_json(load_doc(session, doc_id), full=True)

    @app.post("/api/topic-docs/{doc_id}/refresh", dependencies=[STAFF])
    def topic_doc_refresh(doc_id: int, reselect: bool = False, session: Session = S):
        return doc_json(chuyende.refresh(session, load_doc(session, doc_id), reselect), full=True)

    @app.put("/api/topic-docs/{doc_id}/chua", dependencies=[STAFF])
    def topic_doc_space(doc_id: int, body: SpaceIn, session: Session = S):
        """Đổi khoảng chữa bài sau bài tập tự luyện (giữ các câu đã chọn), biên dịch lại."""
        if body.size is not None and render.space_heights(body.size) is None:
            raise HTTPException(422, "mức khoảng trắng phải là it, vua hoặc nhieu")
        return doc_json(chuyende.refresh(session, load_doc(session, doc_id), space=body.size), full=True)

    @app.delete("/api/topic-docs/{doc_id}", status_code=204, dependencies=[ADMIN])
    def topic_doc_delete(doc_id: int, session: Session = S):
        doc = load_doc(session, doc_id)
        session.delete(doc)
        session.commit()
        shutil.rmtree(chuyende.doc_dir(doc_id), ignore_errors=True)

    @app.get("/api/topic-docs/{doc_id}/chuyen-de.pdf")
    def topic_doc_pdf(doc_id: int, download: bool = False, user: User = U, session: Session = S):
        # học viên xem được chuyên đề gắn vào buổi học của lớp mình
        if not is_staff(user) and doc_id not in classes.topic_doc_ids(session, user.id):
            raise HTTPException(404, f"không có chuyên đề #{doc_id}")
        doc = load_doc(session, doc_id)
        if doc.status != BuildStatus.DONE or not doc.pdf_path or not Path(doc.pdf_path).exists():
            raise HTTPException(404, "chưa có file PDF")
        name = f"chuyen-de-{doc.id}.pdf"
        return FileResponse(doc.pdf_path, media_type="application/pdf", filename=name if download else None,
                            content_disposition_type="attachment" if download else "inline")

    @app.get("/api/topic-docs/{doc_id}/chuyen-de.tex", dependencies=[STAFF])
    def topic_doc_tex(doc_id: int, session: Session = S):
        """File .tex kèm nhd.sty, nhd-hinh.sty (nén .zip) để sửa tiếp ngoài hệ thống."""
        doc = load_doc(session, doc_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("chuyen-de.tex", doc.tex)
            for name in render.STYLE_FILES:
                z.write(render.TEMPLATE_DIR / name, name)
        return Response(buf.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="chuyen-de-{doc.id}-tex.zip"'})

    # ---------- Sinh câu hỏi bằng AI ----------

    @app.get("/api/gen/curriculum", dependencies=[STAFF])
    def gen_curriculum():
        return {"grades": aigen.load_curriculum(), "api": aigen.api_available(), "model": aigen.model_name(), "models": aigen.model_options(),
                "max_count": aigen.MAX_COUNT, "max_total": aigen.MAX_TOTAL,
                "max_prompt": aigen.MAX_PROMPT}

    @app.get("/api/gen/coverage", dependencies=[STAFF])
    def gen_coverage(grade: str, session: Session = S):
        return aigen.coverage(session, grade)

    @app.post("/api/gen/prompt", dependencies=[STAFF])
    def gen_prompt(body: GenParamsIn, session: Session = S):
        try:
            system, user = aigen.build_prompt(session, body.model_dump(mode="json"))
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        return {"system": system, "user": user, "combined": aigen.combined_prompt(system, user)}

    @app.post("/api/gen/check", dependencies=[STAFF])
    def gen_check(body: GenCheckIn, session: Session = S):
        try:
            items = aigen.check_output(session, body.params.model_dump(mode="json"), body.output)
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        for it in items:
            it.pop("parsed")
        return items

    def rows_of(body: GenRowsIn) -> list[dict]:
        return [r.model_dump(mode="json") for r in body.rows]

    @app.post("/api/gen/prompt/multi", dependencies=[STAFF])
    def gen_prompt_multi(body: GenRowsIn, session: Session = S):
        """Prompt gộp nhiều ô để chép sang Claude."""
        try:
            system, user = aigen.build_multi_prompt(session, rows_of(body))
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        return {"system": system, "user": user, "combined": aigen.combined_prompt(system, user)}

    @app.post("/api/gen/check/multi", dependencies=[STAFF])
    def gen_check_multi(body: GenMultiCheckIn, session: Session = S):
        try:
            return aigen.check_multi(session, rows_of(body), body.output)
        except aigen.GenError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/gen/batches/multi", status_code=201)
    def gen_create_multi(body: GenMultiIn, user: User = STAFF, session: Session = S):
        """Một đợt sinh nhiều ô: mỗi ô một lần sinh, chung mã đợt."""
        try:
            with aigen.using_model(body.model if body.mode == "api" else None):
                batches = aigen.create_group(session, rows_of(body), body.mode, body.output,
                                             user_id=user.id, username=user.username, group_id=body.group_id)
        except aigen.GenError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        return {"group_id": batches[0].group_id, "batches": [batch_json(b) for b in batches]}

    # ---------- Sinh biến thể hàng loạt ----------

    @app.post("/api/gen/variants/plan", dependencies=[STAFF])
    def variant_plan(body: VariantPlanIn, session: Session = S):
        """Câu gốc cho đợt sinh biến thể theo chủ đề, theo đề, hoặc theo các câu đang chọn."""
        if body.exam_id is not None:
            exam = load_exam(session, body.exam_id)
            qs = [it.question for it in sorted(exam.items, key=lambda it: (it.section, it.position))]
        elif body.codes:
            qs = [bank.get_question(session, c) for c in body.codes]
        elif body.q and body.q.strip():
            text = body.q.strip()
            qs = list(session.scalars(bank.question_query(text=text, tag=body.tag or None)
                                      .order_by(Question.id).limit(1000)))
        elif body.tag:
            qs = list(session.scalars(bank.question_query(tag=body.tag).order_by(Question.id)))
        else:
            raise HTTPException(422, "cần chọn chủ đề, đề hoặc các câu")
        if body.levels:
            qs = [q for q in qs if q is not None and q.level in body.levels]
        if body.types:
            qs = [q for q in qs if q is not None and q.type in body.types]
        plan = aigen.plan_variants(session, qs, body.computational_only)
        found = {q.code.upper() for q in qs if q is not None}
        typed = bank.code_list(body.q) if body.q and not body.codes and body.exam_id is None else []
        plan["skipped"] += [{"code": c, "reason": "không có trong ngân hàng"} for c in typed if c.upper() not in found]
        if typed:  # nhập nhiều mã: giữ đúng thứ tự đã gõ
            order = {c.upper(): i for i, c in enumerate(typed)}
            plan["sources"].sort(key=lambda q: order.get(q.code.upper(), len(order)))
        sizes = {}
        for q in plan["sources"]:
            if q.variant_group and q.variant_group not in sizes:
                sizes[q.variant_group] = bank.group_size(session, q.variant_group)
        labels = {g.code: g.label for g in session.scalars(
            select(VariantGroup).where(VariantGroup.code.in_(list(sizes))))} if sizes else {}
        return {
            "sources": [{**question_json(q), "n_variants": sizes.get(q.variant_group, 1),
                         "variant_label": labels.get(q.variant_group)} for q in plan["sources"]],
            "skipped": plan["skipped"],
            "max_sources": aigen.MAX_SOURCES, "max_per": aigen.MAX_PER, "pack": aigen.PACK,
        }

    def variant_rows(body: VariantRunIn, session: Session) -> list[dict]:
        try:
            packs = aigen.variant_packs(session, body.codes, body.per, body.param)
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        notes = (body.notes or "").strip() or None
        return [{**p, "notes": notes} for p in packs]

    @app.post("/api/gen/variants/prompts", dependencies=[STAFF])
    def variant_prompts(body: VariantRunIn, session: Session = S):
        """Prompt dán tay, mỗi phần là một gói câu gốc."""
        out = []
        for p in variant_rows(body, session):
            system, user = aigen.build_prompt(session, p)
            out.append({"codes": p["variants_of"], "count": p["count"],
                        "combined": aigen.combined_prompt(system, user)})
        return {"parts": out}

    @app.post("/api/gen/variants/check", dependencies=[STAFF])
    def variant_check(body: VariantRunIn, session: Session = S):
        rows = variant_rows(body, session)
        if len(rows) != 1:
            raise HTTPException(422, "mỗi lần kiểm tra đúng một phần (một prompt)")
        try:
            items = aigen.check_output(session, rows[0], body.output or "")
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        for it in items:
            it.pop("parsed")
        return items

    @app.post("/api/gen/variants/batches", status_code=201)
    def variant_batches(body: VariantRunIn, user: User = STAFF, session: Session = S):
        """Đợt sinh biến thể: mỗi gói câu gốc một lần sinh, chung mã đợt."""
        notes = (body.notes or "").strip() or None
        try:
            with aigen.using_model(body.model if body.mode == "api" else None):
                batches = aigen.create_variant_group(session, body.codes, body.per, body.mode, body.output,
                                                     user_id=user.id, username=user.username, group_id=body.group_id,
                                                     notes=notes, param=body.param)
        except aigen.GenError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        return {"group_id": batches[0].group_id, "batches": [batch_json(b) for b in batches]}

    @app.post("/api/gen/batches", status_code=201)
    def gen_create(body: GenBatchIn, user: User = STAFF, session: Session = S):
        try:
            with aigen.using_model(body.model if body.mode == "api" else None):
                batch = aigen.create_batch(session, body.params.model_dump(mode="json"), body.mode, body.output,
                                           user_id=user.id, username=user.username)
        except aigen.GenError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        return batch_json(batch, full=True)

    # ---------- Claude soạn lý thuyết ----------

    def theory_gen_params(session: Session, body: TheoryGenIn) -> list[dict]:
        out = []
        for path in body.paths:
            t = theory_topic(path)
            miss = theorygen.missing_parts(session, t)
            general = body.general if body.general is not None else (True if body.all_parts else miss["general"])
            if body.dang is not None and len(body.paths) == 1:
                dang = body.dang
            else:
                dang = t["dang"] if body.all_parts else miss["dang"]
            if not general and not dang:
                if len(body.paths) == 1:
                    raise HTTPException(422, f"{t['ten']}: chưa chọn phần nào để soạn")
                continue  # chủ đề đã đủ lý thuyết
            out.append({"path": t["path"], "general": general, "dang": dang, "examples": body.examples,
                        "note": body.note})
        if not out:
            raise HTTPException(422, "các chủ đề đã chọn đều đã có đủ lý thuyết")
        return out

    def theory_batch_json(b: GenerationBatch) -> dict:
        t = theory.find_topic(b.params.get("path", ""))
        return {**batch_json(b), "topic": t["ten"] if t else b.params.get("path"),
                "added": sum(it.get("added", 0) for it in b.items or []),
                "kinds": (b.items or [{}])[0].get("kinds", {}) if b.items else {}}

    @app.post("/api/theory/gen/prompt", dependencies=[STAFF])
    def theory_gen_prompt(body: TheoryGenIn, session: Session = S):
        if len(body.paths) != 1:
            raise HTTPException(422, "cách chép prompt chỉ làm từng chủ đề")
        try:
            p = theorygen.normalize(theory_gen_params(session, body)[0])
        except aigen.GenError as e:
            raise HTTPException(422, str(e))
        system, user = theorygen.build_prompt(session, p)
        return {"params": p, "system": system, "user": user, "combined": aigen.combined_prompt(system, user)}

    @app.post("/api/theory/gen", status_code=201)
    def theory_gen(body: TheoryGenIn, user: User = STAFF, session: Session = S):
        rows = theory_gen_params(session, body)
        if body.mode == "manual" and len(rows) != 1:
            raise HTTPException(422, "cách chép prompt chỉ làm từng chủ đề")
        if len(rows) > theorygen.MAX_TOPICS:
            raise HTTPException(422, f"mỗi đợt tối đa {theorygen.MAX_TOPICS} chủ đề")
        group = f"T{datetime.now():%y%m%d%H%M%S}" if len(rows) > 1 else None
        try:
            with aigen.using_model(body.model if body.mode == "api" else None):
                batches = [theorygen.create(session, r, body.mode, body.output, user_id=user.id,
                                            username=user.username, group_id=group) for r in rows]
        except aigen.GenError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        return [theory_batch_json(b) for b in batches]

    @app.get("/api/theory/gen", dependencies=[STAFF])
    def theory_gen_list(path: str | None = None, session: Session = S):
        return {"api": aigen.api_available(), "model": aigen.model_name(), "models": aigen.model_options(),
                "batches": [theory_batch_json(b) for b in theorygen.batches(session, path)]}

    @app.get("/api/theory/gen/{batch_id}", dependencies=[STAFF])
    def theory_gen_get(batch_id: int, session: Session = S):
        b = load_batch(session, batch_id)
        return {**theory_batch_json(b), "output": b.output, "system_prompt": b.system_prompt,
                "user_prompt": b.user_prompt}

    @app.get("/api/gen/batches", dependencies=[STAFF])
    def gen_list(session: Session = S):
        """Mọi lần sinh (trang Sinh câu AI nhóm theo khung chương trình), kèm số câu còn chờ duyệt."""
        pending = dict(session.execute(
            select(Question.source, func.count())
            .where(Question.status == Status.DRAFT, Question.source.startswith("AI #"))
            .group_by(Question.source)
        ).all())
        rows = session.scalars(select(GenerationBatch).where(GenerationBatch.kind.is_(None))
                               .order_by(GenerationBatch.id.desc()))
        return [batch_json(b, n_pending=pending.get(b.source, 0)) for b in rows]

    def load_batch(session: Session, batch_id: int) -> GenerationBatch:
        b = session.get(GenerationBatch, batch_id)
        if b is None:
            raise HTTPException(404, f"không có lần sinh #{batch_id}")
        return b

    @app.get("/api/gen/batches/{batch_id}", dependencies=[STAFF])
    def gen_get(batch_id: int, session: Session = S):
        return batch_json(load_batch(session, batch_id), full=True)

    @app.post("/api/gen/batches/{batch_id}/retry", dependencies=[STAFF])
    def gen_retry(batch_id: int, session: Session = S):
        b = load_batch(session, batch_id)
        if b.mode != "api" or b.status != BuildStatus.FAILED:
            raise HTTPException(409, "chỉ chạy lại được lần sinh qua API bị lỗi")
        b.status, b.error, b.finished_at = BuildStatus.PENDING, None, None
        session.commit()
        return batch_json(b, full=True)

    # ---------- Sao lưu và khôi phục ----------

    def attachment(name: str) -> dict:
        return {"Content-Disposition": f'attachment; filename="{name}"'}

    @app.get("/api/backup/info", dependencies=[ADMIN])
    def backup_info():
        n_files, size = backup.files_size()
        return {
            "tables": [
                {"name": t, "label": backup.TABLE_NAMES.get(t, t), "count": n}
                for t, n in backup.table_counts(engine).items()
            ],
            "files": n_files,
            "files_size": size,
            "folder": str(backup.backups_dir()),
            "backups": backup.list_backups(),
        }

    @app.get("/api/backup/download", dependencies=[ADMIN])
    def backup_download(files: bool = True):
        """Tạo bản sao lưu và tải về ngay (không giữ lại trên máy chủ)."""
        tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
        try:
            with tmp:
                backup.write_backup(engine, tmp, include_files=files)
        except Exception:
            Path(tmp.name).unlink(missing_ok=True)
            raise
        return FileResponse(
            tmp.name,
            media_type="application/zip",
            filename=backup.backup_name(),
            background=BackgroundTask(Path(tmp.name).unlink, missing_ok=True),
        )

    @app.post("/api/backup/save", status_code=201, dependencies=[ADMIN])
    def backup_save(files: bool = True):
        """Lưu một bản sao lưu vào thư mục sao lưu trên máy chủ."""
        return {"name": backup.save_backup(engine, include_files=files).name}

    def stored(name: str) -> Path:
        try:
            return backup.stored_backup(name)
        except backup.BackupError as e:
            raise HTTPException(404, str(e))

    @app.get("/api/backup/stored/{name}", dependencies=[ADMIN])
    def backup_stored(name: str):
        return FileResponse(stored(name), media_type="application/zip", filename=name)

    @app.delete("/api/backup/stored/{name}", status_code=204, dependencies=[ADMIN])
    def backup_delete(name: str):
        stored(name).unlink()

    async def upload_or_stored(request: Request, name: str | None) -> bytes | Path:
        if name:
            return stored(name)
        body = await request.body()
        if not body:
            raise HTTPException(422, "chưa chọn file sao lưu")
        return body

    @app.post("/api/backup/inspect", dependencies=[ADMIN])
    async def backup_inspect(request: Request, name: str | None = None):
        """Đọc thử file sao lưu (gửi nội dung .zip làm thân yêu cầu, hoặc tên một bản trên máy chủ)."""
        src = await upload_or_stored(request, name)

        def inspect():
            z, archive = backup.open_archive(src)
            with z:
                return backup.summary(archive)

        try:
            return await run_in_threadpool(inspect)
        except backup.BackupError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/backup/restore")
    async def backup_restore(request: Request, response: Response, name: str | None = None,
                             me: User = ADMIN):
        """Thay toàn bộ dữ liệu bằng file sao lưu; dữ liệu hiện tại được lưu một bản trước."""
        src = await upload_or_stored(request, name)
        username = me.username
        try:
            result = await run_in_threadpool(backup.restore, engine, src)
        except backup.BackupError as e:
            raise HTTPException(422, str(e))
        with SessionLocal() as session:
            auth.claim_orphan_attempts(session)
            session.commit()
            # bản sao lưu có tài khoản thì mọi phiên cũ mất; giữ đăng nhập cho người vừa khôi phục
            # nếu tài khoản của họ trong bản đó vẫn là admin
            user = auth.get_user(session, username)
            result["relogin"] = user is None or not user.active or user.role != Role.ADMIN
            if not result["relogin"] and auth.session_user(session, request.cookies.get(COOKIE)) is None:
                set_cookie(response, auth.start_session(session, user))
        return result

    @app.get("/api/export/questions.tex", dependencies=[ADMIN])
    def export_questions(session: Session = S):
        """Toàn bộ câu hỏi theo định dạng soạn, import lại được ở trang Import."""
        rows = session.scalars(select(Question).order_by(Question.code))
        parts = [
            f"% Ngân hàng đề: toàn bộ câu hỏi, xuất lúc {datetime.now():%d/%m/%Y %H:%M}",
            "% Import lại ở trang Import hoặc bằng lệnh: nhd import <file>",
            "",
        ]
        for q in rows:
            if q.status == Status.DRAFT:
                parts.append("% (nháp)")
            parts += [question_to_ex(q), ""]
        name = f"ngan-hang-cau-hoi-{datetime.now():%Y%m%d}.tex"
        return Response("\n".join(parts), media_type="text/plain; charset=utf-8", headers=attachment(name))

    # ---------- Lớp học: lịch, học viên, điểm danh ----------

    def homework_results(session: Session, exam_id: int, user_ids: list[int], due: date | None) -> dict[int, dict]:
        """Kết quả làm đề bài tập của từng tài khoản: số lượt nộp, điểm cao nhất, lần nộp đầu, nộp muộn không."""
        out: dict[int, dict] = {}
        if not user_ids:
            return out
        rows = session.scalars(select(Attempt).where(Attempt.exam_id == exam_id, Attempt.user_id.in_(user_ids),
                                                     Attempt.submitted_at.is_not(None)).order_by(Attempt.submitted_at))
        for a in rows:
            r = out.setdefault(a.user_id, {"done": True, "n": 0, "best": None, "max": a.max_score,
                                           "first_at": a.submitted_at.isoformat(timespec="minutes"), "attempt_id": a.id,
                                           "late": bool(due and a.submitted_at.date() > due)})
            r["n"] += 1
            if a.score is not None and (r["best"] is None or a.score > r["best"]):
                r["best"], r["max"], r["attempt_id"] = a.score, a.max_score, a.id
        return out
    # Admin quản lý lớp, học viên, học phí; Soạn đề xem lịch, ghi nội dung buổi, điểm danh, báo nghỉ, học bù.

    def class_call(session: Session, fn, *args, **kw):
        try:
            out = fn(*args, **kw)
        except classes.ClassError as e:
            session.rollback()
            raise HTTPException(422, str(e))
        session.commit()
        return out

    def load_class(session: Session, class_id: int) -> ClassRoom:
        cls = session.get(ClassRoom, class_id)
        if cls is None:
            raise HTTPException(404, f"không có lớp #{class_id}")
        return cls

    def load_csession(session: Session, sid: int) -> ClassSession:
        s = session.get(ClassSession, sid)
        if s is None:
            raise HTTPException(404, f"không có buổi học #{sid}")
        return s

    def load_student(session: Session, sid: int) -> Student:
        st = session.get(Student, sid)
        if st is None:
            raise HTTPException(404, f"không có học viên #{sid}")
        return st

    def student_json(st: Student, admin: bool) -> dict:
        data = {"id": st.id, "name": st.name}
        if admin:
            data.update(phone=st.phone, parent_name=st.parent_name, parent_phone=st.parent_phone, note=st.note,
                        user_id=st.user_id)
        return data

    def class_json(session: Session, cls: ClassRoom, admin: bool, full: bool = False) -> dict:
        mem = classes.members(session, cls.id)
        now = classes.today()
        data = {
            "id": cls.id, "name": cls.name, "mon": cls.mon, "color": cls.color, "schedule": cls.schedule or [],
            "schedule_text": classes.schedule_text(cls.schedule or []),
            "start_date": cls.start_date.isoformat(), "end_date": cls.end_date.isoformat() if cls.end_date else None,
            "archived": cls.archived, "note": cls.note,
            "n_members": len(classes.members_on(mem, now)),
        }
        if admin:
            pr = classes.prices(session, cls.id)
            data.update(fee_mode=cls.fee_mode, absent_charge=cls.absent_charge, price=classes.price_on(pr, now),
                        prices=[{"id": p.id, "from_date": p.from_date.isoformat(), "price": p.price} for p in pr])
        if full:
            data["members"] = [{"id": m.id, "joined": m.joined.isoformat(),
                                "left_on": m.left_on.isoformat() if m.left_on else None,
                                "active": m.joined <= now and (m.left_on is None or m.left_on >= now),
                                "student": student_json(st, admin)} for m, st in mem]
        return data

    def csession_json(s: ClassSession, att: dict[int, str] | None = None, n_members: int | None = None) -> dict:
        data = {
            "id": s.id, "class_id": s.class_id, "day": s.day.isoformat(), "time_start": s.time_start,
            "time_end": s.time_end, "extra": s.slot_date is None,
            "moved": s.slot_date is not None and (s.slot_date != s.day or s.slot_start != s.time_start),
            "slot_date": s.slot_date.isoformat() if s.slot_date else None,
            "cancelled": s.cancelled, "cancel_reason": s.cancel_reason, "note": s.note, "homework": s.homework,
            "exam_ids": classes.exams_of(s), "topic_doc_ids": classes.docs_of(s),
            "due_date": s.due_date.isoformat() if s.due_date else None,
            "past": classes.is_past(s), "updated_by": s.updated_by,
            "updated_at": s.updated_at.isoformat(timespec="seconds") if s.updated_at else None,
        }
        if att is not None:
            data["absent"] = {"phep": sum(v == "phep" for v in att.values()),
                              "vang": sum(v == "vang" for v in att.values())}
            data["n_members"] = n_members
        return data

    @app.get("/api/classes")
    def list_classes(archived: bool = False, me: User = STAFF, session: Session = S):
        q = select(ClassRoom).order_by(ClassRoom.archived, ClassRoom.name)
        if not archived:
            q = q.where(ClassRoom.archived.is_(False))
        return [class_json(session, c, me.role == Role.ADMIN) for c in session.scalars(q)]

    @app.post("/api/classes", status_code=201)
    def create_class(body: ClassIn, me: User = ADMIN, session: Session = S):
        def make():
            if body.end_date and body.end_date < body.start_date:
                raise classes.ClassError("ngày kết thúc phải sau ngày bắt đầu")
            cls = ClassRoom(name=body.name.strip(), mon=body.mon, color=body.color,
                            schedule=classes.clean_schedule([s.model_dump() for s in body.schedule]),
                            start_date=body.start_date, end_date=body.end_date, fee_mode=body.fee_mode,
                            absent_charge=body.absent_charge, note=body.note)
            session.add(cls)
            session.flush()
            classes.set_price(session, cls, body.price, body.start_date)
            return cls

        cls = class_call(session, make)
        return class_json(session, cls, True, full=True)

    @app.post("/api/classes/import-legacy")
    def import_legacy(body: LegacyImportIn, me: User = ADMIN, session: Session = S):
        """Nhập lớp + buổi dạy từ file sao lưu ứng dụng giảng dạy cũ; `dry_run` chỉ xem trước."""
        try:
            if body.dry_run:
                return legacy_import.preview(session, body.data, body.mark_paid)
            out = legacy_import.run(session, body.data, body.mark_paid, me.username)
        except (legacy_import.ImportError_, billing.BillingError, classes.ClassError) as e:
            session.rollback()
            raise HTTPException(422, str(e))
        session.commit()
        return out

    @app.get("/api/classes/{class_id}")
    def get_class(class_id: int, me: User = STAFF, session: Session = S):
        return class_json(session, load_class(session, class_id), me.role == Role.ADMIN, full=True)

    @app.put("/api/classes/{class_id}")
    def update_class(class_id: int, body: ClassUpdateIn, me: User = ADMIN, session: Session = S):
        cls = load_class(session, class_id)
        fields = body.model_fields_set

        def upd():
            old_start = cls.start_date
            for k in ("name", "mon", "color", "fee_mode", "absent_charge", "note", "archived"):
                if k in fields and (getattr(body, k) is not None or k in ("mon", "note")):
                    setattr(cls, k, getattr(body, k).strip() if k == "name" else getattr(body, k))
            lich = False
            if "schedule" in fields and body.schedule is not None:
                cls.schedule = classes.clean_schedule([s.model_dump() for s in body.schedule])
                lich = True
            if "start_date" in fields and body.start_date is not None and body.start_date != cls.start_date:
                cls.start_date = body.start_date
                lich = True
            if "end_date" in fields and body.end_date != cls.end_date:
                cls.end_date = body.end_date
                lich = True
            if cls.end_date and cls.end_date < cls.start_date:
                raise classes.ClassError("ngày kết thúc phải sau ngày bắt đầu")
            removed = 0
            if lich:
                removed = classes.reschedule(session, cls, body.apply_from or classes.today(), old_start)
            return removed

        removed = class_call(session, upd)
        return {**class_json(session, cls, True, full=True), "removed_sessions": removed}

    @app.delete("/api/classes/{class_id}", dependencies=[ADMIN])
    def delete_class(class_id: int, session: Session = S):
        class_call(session, classes.delete_class, session, load_class(session, class_id))
        return {"deleted": class_id}

    @app.post("/api/classes/{class_id}/prices", dependencies=[ADMIN])
    def add_price(class_id: int, body: PriceIn, session: Session = S):
        cls = load_class(session, class_id)
        class_call(session, classes.set_price, session, cls, body.price, body.from_date)
        return class_json(session, cls, True, full=True)

    @app.delete("/api/classes/{class_id}/prices/{price_id}", dependencies=[ADMIN])
    def delete_price(class_id: int, price_id: int, session: Session = S):
        cls = load_class(session, class_id)
        rows = classes.prices(session, class_id)
        row = next((p for p in rows if p.id == price_id), None)
        if row is None:
            raise HTTPException(404, "không có mức học phí này")
        if len(rows) == 1:
            raise HTTPException(422, "lớp cần ít nhất một mức học phí")
        session.delete(row)
        session.commit()
        return class_json(session, cls, True, full=True)

    @app.post("/api/classes/{class_id}/members", status_code=201, dependencies=[ADMIN])
    def add_member(class_id: int, body: MemberIn, session: Session = S):
        cls = load_class(session, class_id)

        def add():
            if body.student_id is not None:
                st = load_student(session, body.student_id)
            elif body.student is not None:
                st = Student(**{**body.student.model_dump(), "name": body.student.name.strip()})
                session.add(st)
                session.flush()
            else:
                raise classes.ClassError("cần chọn học viên có sẵn hoặc nhập học viên mới")
            return classes.add_member(session, cls, st, body.joined)

        class_call(session, add)
        return class_json(session, cls, True, full=True)

    def load_member(session: Session, class_id: int, member_id: int) -> ClassMember:
        m = session.get(ClassMember, member_id)
        if m is None or m.class_id != class_id:
            raise HTTPException(404, "học viên không thuộc lớp này")
        return m

    @app.put("/api/classes/{class_id}/members/{member_id}", dependencies=[ADMIN])
    def update_member(class_id: int, member_id: int, body: MemberUpdateIn, session: Session = S):
        cls = load_class(session, class_id)
        m = load_member(session, class_id, member_id)
        if "joined" in body.model_fields_set and body.joined is not None:
            m.joined = body.joined
        if "left_on" in body.model_fields_set:
            m.left_on = body.left_on
        if m.left_on is not None and m.left_on < m.joined:
            session.rollback()
            raise HTTPException(422, "ngày nghỉ học phải sau ngày vào lớp")
        session.commit()
        return class_json(session, cls, True, full=True)

    @app.delete("/api/classes/{class_id}/members/{member_id}", dependencies=[ADMIN])
    def remove_member(class_id: int, member_id: int, session: Session = S):
        cls = load_class(session, class_id)
        m = load_member(session, class_id, member_id)
        ids = select(ClassSession.id).where(ClassSession.class_id == class_id)
        if session.scalar(select(Attendance.session_id).where(Attendance.student_id == m.student_id,
                                                              Attendance.session_id.in_(ids)).limit(1)) is not None:
            raise HTTPException(422, "học viên đã có điểm danh trong lớp; hãy đặt ngày nghỉ học thay vì xoá")
        session.delete(m)
        session.commit()
        return class_json(session, cls, True, full=True)

    @app.get("/api/students", dependencies=[ADMIN])
    def list_students(session: Session = S):
        names = {c.id: c.name for c in session.scalars(select(ClassRoom))}
        by_student: dict[int, list] = {}
        for m in session.scalars(select(ClassMember)):
            by_student.setdefault(m.student_id, []).append(
                {"class_id": m.class_id, "name": names.get(m.class_id), "left_on": m.left_on.isoformat() if m.left_on else None})
        return [{**student_json(st, True), "classes": by_student.get(st.id, [])}
                for st in session.scalars(select(Student).order_by(Student.name))]

    @app.post("/api/students", status_code=201, dependencies=[ADMIN])
    def create_student(body: StudentIn, session: Session = S):
        st = Student(**{**body.model_dump(), "name": body.name.strip()})
        session.add(st)
        session.commit()
        return student_json(st, True)

    @app.put("/api/students/{student_id}", dependencies=[ADMIN])
    def update_student(student_id: int, body: StudentUpdateIn, session: Session = S):
        st = load_student(session, student_id)
        for k in body.model_fields_set:
            v = getattr(body, k)
            if k == "name":
                if not v:
                    continue
                v = v.strip()
            setattr(st, k, v)
        session.commit()
        return student_json(st, True)

    @app.delete("/api/students/{student_id}", dependencies=[ADMIN])
    def delete_student(student_id: int, session: Session = S):
        class_call(session, classes.delete_student, session, load_student(session, student_id))
        return {"deleted": student_id}

    @app.get("/api/class-calendar", dependencies=[STAFF])
    def class_calendar(start: date, end: date, class_id: int | None = None, session: Session = S):
        """Các buổi học trong khoảng ngày (sinh thêm buổi theo lịch cố định nếu cần)."""
        if end < start or (end - start).days > classes.MAX_RANGE:
            raise HTTPException(422, f"khoảng ngày không hợp lệ (tối đa {classes.MAX_RANGE} ngày)")
        q = select(ClassRoom)
        if class_id is not None:
            q = q.where(ClassRoom.id == class_id)
        cls_list = list(session.scalars(q))
        for c in cls_list:
            classes.ensure_sessions(session, c, end)
        session.commit()
        ids = [c.id for c in cls_list]
        rows = list(session.scalars(select(ClassSession).where(
            ClassSession.class_id.in_(ids), ClassSession.day >= start, ClassSession.day <= end)
            .order_by(ClassSession.day, ClassSession.time_start)))
        att = classes.attendance_map(session, [r.id for r in rows])
        mem = {c.id: classes.members(session, c.id) for c in cls_list}
        return [csession_json(r, att.get(r.id, {}), len(classes.members_on(mem[r.class_id], r.day))) for r in rows]

    @app.get("/api/class-sessions/{sid}")
    def get_csession(sid: int, me: User = STAFF, session: Session = S):
        s = load_csession(session, sid)
        att = classes.attendance_map(session, [s.id]).get(s.id, {})
        roster = classes.members_on(classes.members(session, s.class_id), s.day)
        # học viên đã điểm danh nhưng nay không còn trong khoảng học (đổi ngày vào / nghỉ lớp): vẫn hiện
        extra = [k for k in att if k not in {st.id for _, st in roster}]
        people = [st for _, st in roster] + [session.get(Student, k) for k in extra if session.get(Student, k)]
        billed = set(session.scalars(select(InvoiceItem.student_id).where(InvoiceItem.session_id == s.id)))
        users = {st.id: st.user_id for st in people}
        exams = []
        for eid in classes.exams_of(s):
            exam = session.get(Exam, eid)
            got = homework_results(session, eid, [u for u in users.values() if u], s.due_date)
            results = {str(k): {"linked": bool(uid), "done": False, **(got.get(uid, {}) if uid else {})}
                       for k, uid in users.items()}
            exams.append({"id": eid, "title": exam.title, "published": bool(exam.published), "results": results}
                         if exam else {"id": eid, "title": None, "missing": True, "results": {}})
        docs = []
        for did in classes.docs_of(s):
            doc = session.get(TopicDoc, did)
            docs.append({"id": doc.id, "title": doc.title, "has_pdf": doc.status == BuildStatus.DONE} if doc
                        else {"id": did, "title": None, "missing": True})
        return {
            "exams": exams,
            "topic_docs": docs,
            **csession_json(s, att, len(roster)),
            "billed": sorted(billed) if me.role == Role.ADMIN else [],
            "class": class_json(session, load_class(session, s.class_id), me.role == Role.ADMIN),
            "attendance": [{"student_id": st.id, "name": st.name, "status": att.get(st.id),
                            "in_class": st.id not in extra, "linked": bool(st.user_id)} for st in people],
        }

    def touch(s: ClassSession, me: User) -> None:
        s.updated_by = me.username
        s.updated_at = datetime.now()

    @app.put("/api/class-sessions/{sid}")
    def update_csession(sid: int, body: SessionUpdateIn, me: User = STAFF, session: Session = S):
        s = load_csession(session, sid)
        f = body.model_fields_set

        def upd():
            if "day" in f and body.day is not None:
                s.day = body.day
            if "time_start" in f and body.time_start:
                s.time_start = body.time_start
            if "time_end" in f and body.time_end:
                s.time_end = body.time_end
            classes.check_times(s.time_start, s.time_end)
            for k in ("note", "homework", "cancel_reason"):
                if k in f:
                    v = (getattr(body, k) or "").strip()
                    setattr(s, k, v or None)
            exam_ids = body.exam_ids if "exam_ids" in f else (
                ([body.exam_id] if body.exam_id is not None else []) if "exam_id" in f else None)
            if exam_ids is not None:
                for eid in exam_ids:
                    if session.get(Exam, eid) is None:
                        raise classes.ClassError(f"không có đề #{eid}")
                classes.set_exams(s, exam_ids or [])
                if not s.exam_ids:
                    s.due_date = None
                elif "due_date" not in f and s.due_date is None:
                    s.due_date = classes.next_session_day(session, s)
            if "due_date" in f and classes.exams_of(s):
                s.due_date = body.due_date or classes.next_session_day(session, s)
            doc_ids = body.topic_doc_ids if "topic_doc_ids" in f else (
                ([body.topic_doc_id] if body.topic_doc_id is not None else []) if "topic_doc_id" in f else None)
            if doc_ids is not None:
                for did in doc_ids:
                    if session.get(TopicDoc, did) is None:
                        raise classes.ClassError(f"không có chuyên đề #{did}")
                classes.set_docs(s, doc_ids or [])
            if "cancelled" in f and body.cancelled is not None:
                if body.cancelled and not s.cancelled and classes.is_billed(session, s):
                    raise classes.ClassError("buổi này đã nằm trong phiếu thu; hãy xoá phiếu trước khi báo nghỉ")
                s.cancelled = body.cancelled
                if not s.cancelled:
                    s.cancel_reason = None
            touch(s, me)

        class_call(session, upd)
        return get_csession(sid, me, session)

    @app.put("/api/class-sessions/{sid}/attendance")
    def save_attendance(sid: int, body: AttendanceIn, me: User = STAFF, session: Session = S):
        s = load_csession(session, sid)
        if s.cancelled:
            raise HTTPException(422, "buổi này đã báo nghỉ")
        allowed = {st.id for _, st in classes.members_on(classes.members(session, s.class_id), s.day)}
        allowed |= set(classes.attendance_map(session, [s.id]).get(s.id, {}))

        def upd():
            for k, v in body.items.items():
                if v is None:
                    row = session.get(Attendance, (s.id, k))
                    if row is not None:
                        session.delete(row)
            classes.set_attendance(session, s, {k: v for k, v in body.items.items() if v is not None}, allowed)
            touch(s, me)

        class_call(session, upd)
        return get_csession(sid, me, session)

    @app.post("/api/classes/{class_id}/sessions", status_code=201)
    def add_csession(class_id: int, body: SessionIn, me: User = STAFF, session: Session = S):
        cls = load_class(session, class_id)

        def add():
            classes.check_times(body.time_start, body.time_end)
            s = ClassSession(class_id=cls.id, day=body.day, time_start=body.time_start, time_end=body.time_end,
                             note=(body.note or "").strip() or None)
            touch(s, me)
            session.add(s)
            session.flush()
            return s

        s = class_call(session, add)
        return get_csession(s.id, me, session)

    @app.delete("/api/class-sessions/{sid}", dependencies=[STAFF])
    def delete_csession(sid: int, session: Session = S):
        class_call(session, classes.delete_session, session, load_csession(session, sid))
        return {"deleted": sid}

    @app.get("/api/my-classes")
    def my_classes(start: date | None = None, end: date | None = None, user: User = need(Role.STUDENT),
                   session: Session = S):
        """Học viên: các lớp của mình, buổi học (nội dung, bài tập, đề, chuyên đề) và tình trạng làm bài."""
        today = classes.today()
        start = start or today - timedelta(days=45)
        end = end or today + timedelta(days=30)
        mems = classes.my_memberships(session, user.id)
        rows = classes.my_sessions(session, user.id, start, end)
        session.commit()  # có thể vừa sinh thêm buổi
        exam_ids = {e for s, _ in rows for e in classes.exams_of(s)}
        exams = {e.id: e for e in session.scalars(select(Exam).where(Exam.id.in_(exam_ids)))} if exam_ids else {}
        docs_ids = {d for s, _ in rows for d in classes.docs_of(s)}
        docs = {d.id: d for d in session.scalars(select(TopicDoc).where(TopicDoc.id.in_(docs_ids)))} if docs_ids else {}
        done = {eid: homework_results(session, eid, [user.id], None).get(user.id) for eid in exams}
        out = []
        for s, _m in rows:
            def result(eid: int):
                r = done.get(eid)
                return {**r, "late": bool(s.due_date and r["first_at"][:10] > s.due_date.isoformat())} if r else None

            out.append({
                **{k: v for k, v in csession_json(s).items() if k not in ("updated_by", "updated_at", "slot_date")},
                "exams": [{"id": e.id, "title": e.title, "result": result(e.id)}
                          for e in (exams.get(x) for x in classes.exams_of(s)) if e],
                "topic_docs": [{"id": d.id, "title": d.title,
                                "pdf": f"/api/topic-docs/{d.id}/chuyen-de.pdf" if d.status == BuildStatus.DONE else None}
                               for d in (docs.get(x) for x in classes.docs_of(s)) if d],
            })
        return {
            "linked": bool(mems),
            "classes": [{"id": c.id, "name": c.name, "color": c.color, "schedule_text": classes.schedule_text(c.schedule or []),
                         "joined": m.joined.isoformat(), "left_on": m.left_on.isoformat() if m.left_on else None}
                        for m, _st, c in mems],
            "sessions": out,
        }

    # ---------- Lớp học: thu tiền (chỉ Admin) ----------

    def billing_call(session: Session, fn, *args, **kw):
        try:
            out = fn(*args, **kw)
        except (billing.BillingError, classes.ClassError) as e:
            session.rollback()
            raise HTTPException(422, str(e))
        session.commit()
        return out

    def load_invoice(session: Session, inv_id: int) -> Invoice:
        inv = session.get(Invoice, inv_id)
        if inv is None:
            raise HTTPException(404, f"không có phiếu thu #{inv_id}")
        return inv

    def invoice_json(session: Session, inv: Invoice, paid: int, names: dict, full: bool = False) -> dict:
        total = inv.amount - inv.discount
        st = billing.status(total, paid)
        n_items, n_months = session.execute(select(func.count(), func.count(InvoiceItem.month))
                                            .where(InvoiceItem.invoice_id == inv.id)).one()
        data = {
            "id": inv.id, "code": f"PT-{inv.id:04d}", "class_id": inv.class_id, "class_name": names["class"].get(inv.class_id),
            "student_id": inv.student_id, "student_name": names["student"].get(inv.student_id),
            "from_date": inv.from_date.isoformat(), "to_date": inv.to_date.isoformat(), "n_items": n_items, "monthly": n_months > 0,
            "amount": inv.amount, "discount": inv.discount, "total": total, "paid": paid, "left": max(0, total - paid),
            "status": st, "status_name": billing.STATUS_NAMES[st], "note": inv.note, "created_by": inv.created_by,
            "created_at": inv.created_at.isoformat(timespec="seconds"),
        }
        if full:
            items = list(session.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == inv.id)
                                         .order_by(InvoiceItem.day)))
            data["items"] = [{"day": x.day.isoformat(), "month": x.month, "price": x.price, "session_id": x.session_id}
                             for x in items]
            data["payments"] = [{"id": p.id, "amount": p.amount, "paid_on": p.paid_on.isoformat(), "method": p.method,
                                 "note": p.note, "created_by": p.created_by}
                                for p in session.scalars(select(Payment).where(Payment.invoice_id == inv.id)
                                                         .order_by(Payment.paid_on, Payment.id))]
            data["message"] = billing.message(load_class(session, inv.class_id), load_student(session, inv.student_id),
                                              inv, items, paid)
        return data

    def name_maps(session: Session) -> dict:
        return {"class": dict(session.execute(select(ClassRoom.id, ClassRoom.name)).all()),
                "student": dict(session.execute(select(Student.id, Student.name)).all())}

    def billing_rows(session: Session, body: BillingIn):
        cls = load_class(session, body.class_id)
        try:
            rows, chosen = billing.compute(session, cls, body.mode, body.start, body.end, body.session_ids, body.months)
        except billing.BillingError as e:
            raise HTTPException(422, str(e))
        return cls, rows, chosen

    @app.get("/api/billing/options", dependencies=[ADMIN])
    def billing_options(class_id: int, session: Session = S):
        """Các buổi đã dạy (hoặc các tháng, lớp trọn gói) để chọn khi thu tiền, kèm số học viên đã thu / chưa thu."""
        cls = load_class(session, class_id)
        taught = billing.taught_sessions(session, cls)
        session.commit()
        rows, _ = billing.compute(session, cls, "all")
        todo: dict = {}
        for r in rows:
            for x in r.lines:
                k = x.session_id if x.month is None else x.month
                todo[k] = todo.get(k, 0) + 1
        if cls.fee_mode == "thang":
            months = sorted({billing.month_key(s.day) for s in taught})
            return {"fee_mode": "thang", "months": [{"month": m, "unbilled": todo.get(m, 0)} for m in months]}
        return {"fee_mode": "buoi", "sessions": [
            {"id": s.id, "day": s.day.isoformat(), "time_start": s.time_start, "unbilled": todo.get(s.id, 0)}
            for s in taught]}

    @app.post("/api/billing/preview", dependencies=[ADMIN])
    def billing_preview(body: BillingIn, session: Session = S):
        cls, rows, chosen = billing_rows(session, body)
        session.commit()
        return {
            "class_id": cls.id, "fee_mode": cls.fee_mode, "absent_charge": cls.absent_charge,
            "n_chosen": len(chosen),
            "rows": [{"student_id": r.student.id, "name": r.student.name, "n": len(r.lines), "amount": r.amount,
                      "phep": len(r.phep), "vang_free": len(r.vang_free), "billed": r.billed,
                      "vang": sum(x.status == "vang" for x in r.lines),
                      "days": [x.day.isoformat() if x.month is None else x.month for x in r.lines]} for r in rows],
            "total": sum(r.amount for r in rows),
        }

    @app.post("/api/invoices", status_code=201)
    def create_invoices(body: InvoiceCreateIn, me: User = ADMIN, session: Session = S):
        cls, rows, _ = billing_rows(session, body)
        made = billing_call(session, billing.create_invoices, session, cls, rows,
                            set(body.students) if body.students is not None else None, body.discounts, body.note,
                            me.username)
        names = name_maps(session)
        return [invoice_json(session, inv, 0, names) for inv in made]

    @app.get("/api/billing/stats", dependencies=[ADMIN])
    def billing_stats(start: date, end: date, session: Session = S):
        if end < start or (end - start).days > 3700:
            raise HTTPException(422, "khoảng ngày không hợp lệ")
        out = billing.stats(session, start, end)
        session.commit()  # có thể vừa sinh thêm buổi theo lịch
        return out

    @app.get("/api/billing/export.csv", dependencies=[ADMIN])
    def billing_export(start: date, end: date, kind: Literal["thu", "phieu"] = "thu", session: Session = S):
        """CSV (UTF-8 có BOM, dấu phẩy) mở thẳng bằng Excel: sổ thu tiền hoặc danh sách phiếu thu."""
        rows = (billing.payments_csv_rows if kind == "thu" else billing.invoices_csv_rows)(session, start, end)
        buf = io.StringIO()
        csv.writer(buf).writerows(rows)
        name = f"{'so-thu-tien' if kind == 'thu' else 'phieu-thu'}-{start:%Y%m%d}-{end:%Y%m%d}.csv"
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers=attachment(name))

    @app.get("/api/invoices", dependencies=[ADMIN])
    def list_invoices(class_id: int | None = None, student_id: int | None = None, status: str | None = None,
                      session: Session = S):
        q = select(Invoice).order_by(Invoice.created_at.desc(), Invoice.id.desc())
        if class_id is not None:
            q = q.where(Invoice.class_id == class_id)
        if student_id is not None:
            q = q.where(Invoice.student_id == student_id)
        invs = list(session.scalars(q))
        paid = billing.paid_map(session, [i.id for i in invs])
        names = name_maps(session)
        out = [invoice_json(session, i, paid.get(i.id, 0), names) for i in invs]
        return [x for x in out if status is None or x["status"] == status]

    @app.get("/api/invoices/{inv_id}", dependencies=[ADMIN])
    def get_invoice(inv_id: int, session: Session = S):
        inv = load_invoice(session, inv_id)
        return invoice_json(session, inv, billing.paid_map(session, [inv.id]).get(inv.id, 0), name_maps(session), True)

    @app.delete("/api/invoices/{inv_id}", dependencies=[ADMIN])
    def delete_invoice(inv_id: int, session: Session = S):
        billing_call(session, billing.delete_invoice, session, load_invoice(session, inv_id))
        return {"deleted": inv_id}

    @app.post("/api/invoices/{inv_id}/payments", status_code=201)
    def add_payment(inv_id: int, body: PaymentIn, me: User = ADMIN, session: Session = S):
        inv = load_invoice(session, inv_id)
        billing_call(session, billing.add_payment, session, inv, body.amount, body.paid_on, body.method, body.note,
                     me.username)
        return get_invoice(inv_id, session)

    @app.delete("/api/payments/{pay_id}", dependencies=[ADMIN])
    def delete_payment(pay_id: int, session: Session = S):
        p = session.get(Payment, pay_id)
        if p is None:
            raise HTTPException(404, f"không có lần thu #{pay_id}")
        inv_id = p.invoice_id
        session.delete(p)
        session.commit()
        return get_invoice(inv_id, session)

    # Giao diện web đã build (src/nganhangde/web); mọi đường dẫn khác trả về index.html
    if (WEB_DIST / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            root = WEB_DIST.resolve()
            target = (root / path).resolve()
            if path and target.is_file() and root in target.parents:
                return FileResponse(target)
            return FileResponse(root / "index.html")

    return app
