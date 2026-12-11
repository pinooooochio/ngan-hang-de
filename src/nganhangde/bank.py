"""Ngân hàng câu hỏi: lưu câu đã phân tích, cây thẻ, tìm kiếm."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from .models import Choice, Level, Passage, Question, QuestionTag, QuestionType, Status, TaxonomyNode, VariantGroup
from .parser import ParsedPassage, ParsedQuestion, slugify


class BankError(Exception):
    pass


def get_or_create_path(session: Session, names: list[str]) -> TaxonomyNode:
    """Tạo (nếu chưa có) chuỗi nút theo tên, trả về nút cuối."""
    parent: TaxonomyNode | None = None
    path = ""
    for name in names:
        slug = slugify(name)
        path = f"{path}/{slug}" if path else slug
        node = session.scalar(select(TaxonomyNode).where(TaxonomyNode.path == path))
        if node is None:
            node = TaxonomyNode(slug=slug, name=name, path=path, parent=parent)
            session.add(node)
            session.flush()
        parent = node
    assert parent is not None
    return parent


def next_code(session: Session) -> str:
    n = session.scalar(select(func.count(Question.id))) or 0
    while True:
        n += 1
        code = f"Q{n:05d}"
        if session.scalar(select(Question.id).where(Question.code == code)) is None:
            return code


def get_question(session: Session, code: str) -> Question | None:
    return session.scalar(select(Question).where(Question.code == code))


# ---------- Đoạn văn dùng chung ----------


def get_passage(session: Session, code: str | None) -> Passage | None:
    if not code:
        return None
    return session.scalar(select(Passage).where(Passage.code == code))


def ensure_passage(session: Session, pp: ParsedPassage) -> Passage:
    """Bản ghi đoạn văn của một nhóm câu vừa đọc: theo mã @doanvan nếu có (cập nhật nội dung), không thì
    đoạn trùng nội dung đã có, không thì tạo mới. Các câu cùng đoạn trong một lần lưu dùng chung bản ghi."""
    if pp.saved_code:
        found = get_passage(session, pp.saved_code)
        if found is not None:
            return found
    p = get_passage(session, pp.code)
    if p is None:
        p = session.scalar(select(Passage).where(Passage.content_hash == pp.content_hash())
                           .where(Passage.instruction == pp.instruction))
    if p is None:
        p = Passage(code=pp.code or "", instruction=pp.instruction, content=pp.content,
                    content_hash=pp.content_hash())
        session.add(p)
        session.flush()
        if not p.code:
            p.code = f"D-{p.id:06d}"
    else:
        p.instruction, p.content, p.content_hash = pp.instruction, pp.content, pp.content_hash()
    session.flush()
    pp.saved_code = p.code
    return p


def prune_passages(session: Session, codes) -> None:
    """Xoá các đoạn văn không còn câu nào."""
    for code in {c for c in codes if c}:
        if session.scalar(select(Question.id).where(Question.passage_code == code).limit(1)) is None:
            p = get_passage(session, code)
            if p is not None:
                session.delete(p)
    session.flush()


def passage_members(session: Session, code: str | None, approved_only: bool = False) -> list[Question]:
    """Các câu của đoạn văn theo thứ tự trong đoạn."""
    if not code:
        return []
    stmt = select(Question).where(Question.passage_code == code)
    if approved_only:
        stmt = stmt.where(Question.status == Status.APPROVED)
    return list(session.scalars(stmt.order_by(Question.passage_pos, Question.id)))


def save_passage(session: Session, code: str, parsed: list[ParsedQuestion], status: Status = Status.DRAFT
                 ) -> tuple[list[Question], list[str]]:
    """Lưu cả cụm đoạn văn `code` từ mã nguồn đã sửa: câu có @id của cụm thì cập nhật, câu không có @id thì
    thêm mới (trạng thái `status`), câu bị bỏ khỏi mã nguồn thì tách khỏi đoạn (vẫn giữ trong ngân hàng).
    Trả về (các câu của đoạn, mã các câu đã tách ra)."""
    p = get_passage(session, code)
    if p is None:
        raise BankError(f"không có đoạn văn {code}")
    if not parsed:
        raise BankError("không có câu nào")
    pp = parsed[0].passage
    if pp is None or any(pq.passage is not pp for pq in parsed):
        raise BankError("mã nguồn phải là đúng một khối \\begin{doanvan}...\\end{doanvan} chứa các câu của đoạn")
    if pp.code and pp.code != code:
        raise BankError(f"dòng @doanvan ghi {pp.code}, đang sửa đoạn {code}")
    pp.code = code
    old = {q.code: q for q in passage_members(session, code)}
    errors = []
    for pq in parsed:
        own = old.get(pq.code) if pq.code else None
        if pq.code and own is None and get_question(session, pq.code) is not None:
            errors.append(f"câu {pq.code} thuộc đoạn khác hoặc là câu lẻ, bỏ @id để thêm câu mới")
            continue
        try:
            _check_conflicts(session, pq, own.id if own else None)
        except BankError as e:
            errors.append(f"câu {pq.passage_pos}: {e}")
    if errors:
        raise BankError("; ".join(errors))
    kept: list[Question] = []
    for pq in parsed:
        q = old.pop(pq.code, None) if pq.code else None
        if q is None:
            q = Question(code=pq.code or next_code(session), status=status, source=pq.source)
            session.add(q)
        else:
            q.version += 1
        _apply(session, q, pq)
        session.flush()
        kept.append(q)
    for q in old.values():
        q.passage_code, q.passage_pos = None, None
    session.commit()
    return kept, list(old)


def _apply(session: Session, q: Question, pq: ParsedQuestion) -> None:
    """Ghi nội dung câu đã phân tích vào bản ghi `q`."""
    q.type = pq.type
    q.level = pq.level
    q.stem_latex = pq.stem
    q.solution_latex = pq.solution
    q.short_answer = pq.short_answer
    q.ex_id = pq.ex_id
    q.params = pq.params
    if pq.source:
        q.source = pq.source
    q.content_hash = pq.content_hash()
    q.choices = [
        Choice(position=i, content_latex=c.content, is_correct=c.is_correct, pinned=c.pinned)
        for i, c in enumerate(pq.choices)
    ]
    q.tags = list({id(n): n for n in (get_or_create_path(session, t) for t in pq.tags)}.values())
    if pq.passage is not None:
        q.passage_code = ensure_passage(session, pq.passage).code
        q.passage_pos = pq.passage_pos


def _check_conflicts(session: Session, pq: ParsedQuestion, own_id: int | None) -> None:
    if not pq.ok:
        raise BankError("; ".join(pq.errors))
    dup = session.scalar(select(Question).where(Question.content_hash == pq.content_hash()))
    if dup is not None and dup.id != own_id:
        raise BankError(f"trùng nội dung với câu {dup.code}")
    if pq.code:
        other = get_question(session, pq.code)
        if other is not None and other.id != own_id:
            raise BankError(f"mã câu {pq.code} đã được dùng")


def create_question(session: Session, pq: ParsedQuestion, status: Status = Status.DRAFT) -> Question:
    _check_conflicts(session, pq, None)
    q = Question(code=pq.code or next_code(session), status=status, source=pq.source)
    _apply(session, q, pq)
    session.add(q)
    session.commit()
    return q


def update_question(session: Session, code: str, pq: ParsedQuestion) -> Question:
    """Cập nhật câu hỏi. Mã câu đổi được qua `@id`. Đề đã sinh giữ bản chụp riêng nên không bị ảnh hưởng."""
    q = get_question(session, code)
    if q is None:
        raise BankError(f"không có câu {code}")
    _check_conflicts(session, pq, q.id)
    if pq.code:
        q.code = pq.code
    _apply(session, q, pq)
    q.version += 1
    session.commit()
    return q


def delete_question(session: Session, code: str) -> None:
    from .models import ExamItem

    q = get_question(session, code)
    if q is None:
        raise BankError(f"không có câu {code}")
    if session.scalar(select(ExamItem.id).where(ExamItem.question_id == q.id)):
        raise BankError(f"câu {code} đã nằm trong một đề, không xoá được")
    session.execute(QuestionTag.__table__.delete().where(QuestionTag.question_id == q.id))
    group, passage = q.variant_group, q.passage_code
    session.delete(q)
    session.flush()
    fix_groups(session, [group])
    prune_passages(session, [passage])
    session.commit()


def bulk_update(
    session: Session,
    codes: list[str],
    add_tag: list[str] | None = None,
    level: Level | None = None,
    status: Status | None = None,
    set_tag: list[str] | None = None,
) -> int:
    """Gắn thêm thẻ, đổi hẳn thẻ (`set_tag` thay mọi thẻ cũ), đặt mức độ hoặc trạng thái cho nhiều câu."""
    node = get_or_create_path(session, add_tag) if add_tag else None
    only = get_or_create_path(session, set_tag) if set_tag else None
    qs = list(session.scalars(select(Question).where(Question.code.in_(codes))))
    old = {n.path for q in qs for n in q.tags} if only is not None else set()
    for q in qs:
        if only is not None:
            q.tags = [only]
        if node is not None and node not in q.tags:
            q.tags.append(node)
        if level is not None:
            q.level = level
        if status is not None:
            q.status = status
    session.flush()
    for path in old:
        prune_tags(session, path)
    session.commit()
    return len(qs)


def bulk_delete(session: Session, codes: list[str]) -> tuple[int, list[str]]:
    """Xoá nhiều câu; câu đã nằm trong đề thì giữ lại. Trả về (số câu đã xoá, mã câu giữ lại)."""
    from .models import ExamItem

    qs = list(session.scalars(select(Question).where(Question.code.in_(codes))))
    used = set(session.scalars(select(ExamItem.question_id).where(ExamItem.question_id.in_([q.id for q in qs]))))
    old = {n.path for q in qs for n in q.tags}
    kept = [q.code for q in qs if q.id in used]
    groups = {q.variant_group for q in qs if q.id not in used}
    passages = {q.passage_code for q in qs if q.id not in used}
    for q in qs:
        if q.id not in used:
            q.tags = []
            session.delete(q)
    session.flush()
    fix_groups(session, groups)
    prune_passages(session, passages)
    for path in old:
        prune_tags(session, path)
    session.commit()
    return len(qs) - len(kept), kept


def tag_path(tag: str) -> str:
    """Đường dẫn slug từ tên ("Lớp 12 / Vectơ") hoặc slug ("lop-12/vecto")."""
    return "/".join(slugify(p) for p in tag.split("/") if p.strip())


def _subtree(path: str):
    return (TaxonomyNode.path == path) | TaxonomyNode.path.startswith(path + "/")


def prune_tags(session: Session, path: str) -> int:
    """Xoá các nút không còn câu nào trong nhánh, từ `path` đi lên gốc (kể cả nút con của nó)."""
    n = 0
    parts = path.split("/")
    candidates = list(session.scalars(select(TaxonomyNode).where(_subtree(path))))
    candidates += list(session.scalars(
        select(TaxonomyNode).where(TaxonomyNode.path.in_(["/".join(parts[:i]) for i in range(1, len(parts))]))
    ))
    for node in sorted(candidates, key=lambda x: -x.path.count("/")):
        used = session.scalar(
            select(QuestionTag.question_id)
            .join(TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id)
            .where(_subtree(node.path))
            .limit(1)
        )
        has_children = session.scalar(select(TaxonomyNode.id).where(TaxonomyNode.parent_id == node.id).limit(1))
        if used is None and has_children is None:
            session.delete(node)
            session.flush()
            n += 1
    return n


def move_tag(session: Session, source: str, target: list[str]) -> int:
    """Chuyển mọi câu có thẻ thuộc nhánh `source` sang thẻ `target` (thay các thẻ trong nhánh đó,
    giữ thẻ khác), rồi xoá các nút đã trống. Trả về số câu được chuyển. Nếu đích nằm trong nhánh
    nguồn (ví dụ chương -> một chủ đề của chương) thì chỉ chuyển câu gắn đúng nút nguồn."""
    src = tag_path(source)
    dst_path = tag_path(" / ".join(target))
    if dst_path == src:
        raise BankError("thẻ đích trùng thẻ nguồn")
    inside = dst_path.startswith(src + "/")
    nodes = list(session.scalars(select(TaxonomyNode).where(TaxonomyNode.path == src if inside else _subtree(src))))
    ids = {n.id for n in nodes}
    qs = list(session.scalars(
        select(Question).where(Question.id.in_(select(QuestionTag.question_id).where(QuestionTag.node_id.in_(ids))))
    )) if ids else []
    if not qs:
        return 0
    dst = get_or_create_path(session, target)
    for q in qs:
        rest = [n for n in q.tags if n.id not in ids]
        q.tags = rest + ([dst] if dst not in rest else [])
    session.flush()
    prune_tags(session, src)
    session.commit()
    return len(qs)


def count_in_tag(session: Session, tag: str) -> int:
    return session.scalar(
        select(func.count(func.distinct(QuestionTag.question_id)))
        .join(TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id)
        .where(_subtree(tag_path(tag)))
    ) or 0


@dataclass
class ImportItem:
    index: int
    parsed: ParsedQuestion
    state: str  # "new" | "duplicate" | "error"
    duplicate_of: str | None = None


def preview_import(session: Session, parsed: list[ParsedQuestion]) -> list[ImportItem]:
    """Phân loại từng câu: mới, trùng (với ngân hàng hoặc với câu trước trong cùng file), lỗi."""
    items = []
    seen: dict[str, int] = {}
    seen_codes: set[str] = set()
    for i, pq in enumerate(parsed):
        h = pq.content_hash()
        if pq.code and pq.ok:
            if pq.code in seen_codes:
                pq.errors.append(f"mã câu {pq.code} lặp lại trong file")
            else:
                other = get_question(session, pq.code)
                if other is not None and other.content_hash != h:
                    pq.errors.append(f"mã câu {pq.code} đã tồn tại với nội dung khác")
            seen_codes.add(pq.code)
        if not pq.ok:
            items.append(ImportItem(i, pq, "error"))
            continue
        existing = session.scalar(select(Question).where(Question.content_hash == h))
        if existing is not None:
            items.append(ImportItem(i, pq, "duplicate", existing.code))
        elif h in seen:
            items.append(ImportItem(i, pq, "duplicate", f"câu thứ {seen[h] + 1} trong file"))
        else:
            seen[h] = i
            items.append(ImportItem(i, pq, "new"))
    return items


@dataclass
class ImportReport:
    added: list[str] = field(default_factory=list)
    duplicates: list[tuple[int, str]] = field(default_factory=list)  # (dòng, mã câu đã có)
    failed: list[ParsedQuestion] = field(default_factory=list)
    warned: list[ParsedQuestion] = field(default_factory=list)


def import_questions(
    session: Session,
    parsed: list[ParsedQuestion],
    source: str | None = None,
    status: Status = Status.APPROVED,
    dry_run: bool = False,
    only: set[int] | None = None,
    extra_tag: list[str] | None = None,
    default_level: Level | None = None,
) -> ImportReport:
    """Lưu các câu mới. `only`: chỉ lưu các câu có chỉ số này; `extra_tag`: gắn thêm một thẻ cho mọi câu;
    `default_level`: mức độ cho câu chưa có."""
    report = ImportReport()
    for item in preview_import(session, parsed):
        pq = item.parsed
        if only is not None and item.index not in only:
            continue
        if item.state == "error":
            report.failed.append(pq)
            continue
        if item.state == "duplicate":
            report.duplicates.append((pq.line, item.duplicate_of or ""))
            continue
        if extra_tag and extra_tag not in pq.tags:
            pq.tags.append(extra_tag)
        if pq.level is None and default_level is not None:
            pq.level = default_level
        if pq.warnings:
            report.warned.append(pq)
        if dry_run:
            report.added.append(pq.code or f"(dòng {pq.line})")
            continue
        q = Question(code=pq.code or next_code(session), status=status, source=pq.source or source)
        _apply(session, q, pq)
        session.add(q)
        session.flush()
        report.added.append(q.code)
    if dry_run:
        session.rollback()
    else:
        session.commit()
    return report


def _tag_filter(tag: str):
    prefix = tag_path(tag)
    return (
        select(QuestionTag.question_id)
        .join(TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id)
        .where((TaxonomyNode.path == prefix) | TaxonomyNode.path.startswith(prefix + "/"))
    )


CODE_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")


def code_list(text: str | None) -> list[str]:
    """Ô tìm có dạng "Q00001, Q00005; 12V-004": trả về danh sách mã (rỗng nếu không phải dạng này)."""
    if not text or not re.search(r"[,;\n]", text):
        return []
    parts = [p.strip() for p in re.split(r"[,;\n]+", text) if p.strip()]
    if parts and all(CODE_TOKEN.match(p) for p in parts):
        return list(dict.fromkeys(parts))
    return []


def question_query(
    tag: str | None = None,
    level: Level | None = None,
    type: QuestionType | None = None,
    status: Status | None = None,
    text: str | None = None,
    source: str | None = None,
    group: str | None = None,
    mon: str | None = None,
) -> Select:
    """Câu truy vấn lọc câu hỏi. `tag` là đường dẫn slug hoặc tên; khớp cả các nút con. `mon` lọc theo môn
    học (gốc thẻ)."""
    from . import subjects

    stmt = select(Question)
    cond = subjects.question_filter(mon, Question.id)
    if cond is not None:
        stmt = stmt.where(cond)
    if tag:
        stmt = stmt.where(Question.id.in_(_tag_filter(tag)))
    if level:
        stmt = stmt.where(Question.level == level)
    if type:
        stmt = stmt.where(Question.type == type)
    if status:
        stmt = stmt.where(Question.status == status)
    if group:
        stmt = stmt.where(Question.variant_group == group)
    if source:
        # nhiều nguồn ngăn bởi "|" (ví dụ các lần sinh của một đợt: "AI #3|AI #4")
        sources = [s for s in source.split("|") if s]
        stmt = stmt.where(Question.source.in_(sources) if len(sources) > 1 else Question.source == source)
    codes = code_list(text)
    if codes:
        # nhiều mã câu cách nhau bằng dấu phẩy / chấm phẩy / xuống dòng: tìm đúng các câu đó
        stmt = stmt.where(func.upper(Question.code).in_([c.upper() for c in codes]))
    elif text:
        like = f"%{text}%"
        stmt = stmt.where(
            Question.stem_latex.ilike(like) | Question.code.ilike(like) | Question.solution_latex.ilike(like)
        )
    return stmt


def find_questions(
    session: Session,
    tag: str | None = None,
    level: Level | None = None,
    type: QuestionType | None = None,
    approved_only: bool = False,
    mon: str | None = None,
) -> list[Question]:
    stmt = question_query(tag, level, type, Status.APPROVED if approved_only else None, mon=mon)
    return list(session.scalars(stmt.order_by(Question.code)))


def level_counts(session: Session, type: QuestionType | None = None) -> dict[str, dict[str, int]]:
    """Số câu đã duyệt theo mức độ cho MỌI nút thẻ (tính cả nút con), dạng {đường dẫn: {NB, TH, VD, VDC, all, doan,
    le}}: `doan` là số đoạn văn, `le` số câu không thuộc đoạn văn.
    Câu gắn nhiều thẻ cùng nhánh chỉ tính một lần cho mỗi nút. Dùng để hiện số câu có sẵn khi chọn chủ đề ghép đề."""
    stmt = (
        select(Question.id, Question.level, TaxonomyNode.path, Question.passage_code)
        .join(QuestionTag, QuestionTag.question_id == Question.id)
        .join(TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id)
        .where(Question.status == Status.APPROVED)
    )
    if type:
        stmt = stmt.where(Question.type == type)
    seen: dict[str, set[int]] = {}
    seen_doan: dict[str, set[str]] = {}
    out: dict[str, dict[str, int]] = {}
    for qid, level, path, pcode in session.execute(stmt):
        parts = path.split("/")
        for k in range(1, len(parts) + 1):
            prefix = "/".join(parts[:k])
            ids = seen.setdefault(prefix, set())
            if qid in ids:
                continue
            ids.add(qid)
            c = out.setdefault(prefix, {"NB": 0, "TH": 0, "VD": 0, "VDC": 0, "all": 0, "doan": 0, "le": 0})
            if pcode:
                d = seen_doan.setdefault(prefix, set())
                if pcode not in d:
                    d.add(pcode)
                    c["doan"] += 1
            else:
                c["le"] += 1
            lv = level.value if hasattr(level, "value") else str(level)
            if lv in c:
                c[lv] += 1
            c["all"] += 1
    return out


def tag_tree(session: Session, order: dict[str, int] | None = None) -> list[tuple[TaxonomyNode, int, int]]:
    """Trả về (nút, độ sâu, số câu thuộc nút và các nút con), duyệt theo thứ tự cây. Nút có trong
    `order` (đường dẫn -> thứ tự, ví dụ thứ tự khung chương trình) đứng trước, còn lại theo tên."""
    order = order or {}
    nodes = list(session.scalars(select(TaxonomyNode).order_by(TaxonomyNode.name)))
    nodes.sort(key=lambda n: order.get(n.path, len(order)))
    children: dict[int | None, list[TaxonomyNode]] = {}
    for node in nodes:
        children.setdefault(node.parent_id, []).append(node)

    out: list[tuple[TaxonomyNode, int, int]] = []

    def visit(node: TaxonomyNode, depth: int) -> None:
        count = session.scalar(
            select(func.count(func.distinct(QuestionTag.question_id)))
            .join(TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id)
            .where((TaxonomyNode.path == node.path) | TaxonomyNode.path.startswith(node.path + "/"))
        )
        out.append((node, depth, count or 0))
        for child in children.get(node.id, []):
            visit(child, depth + 1)

    for root in children.get(None, []):
        visit(root, 0)
    return out


def variant_members(session: Session, q: Question) -> list[Question]:
    """Các câu cùng nhóm biến thể với `q` (gồm cả `q`); câu chưa có nhóm thì chỉ có chính nó."""
    if not q.variant_group:
        return [q]
    return list(session.scalars(select(Question).where(Question.variant_group == q.variant_group).order_by(Question.id)))


def tag_names(node: TaxonomyNode) -> list[str]:
    """Danh sách tên từ gốc đến nút, ví dụ ["Lớp 12", "Vectơ trong không gian"]."""
    names = []
    cur: TaxonomyNode | None = node
    while cur is not None:
        names.append(cur.name)
        cur = cur.parent
    return names[::-1]


# ---------- Nhóm biến thể ----------


class GroupError(Exception):
    pass


def get_group(session: Session, code: str | None) -> VariantGroup | None:
    if not code:
        return None
    return session.scalar(select(VariantGroup).where(VariantGroup.code == code))


def new_group(session: Session, origin: Question, label: str | None = None) -> VariantGroup:
    """Tạo nhóm mới lấy `origin` làm câu gốc (thẻ, mức độ, loại câu của nhóm theo câu gốc)."""
    g = VariantGroup(code="", origin_code=origin.code, label=(label or "").strip() or None,
                     tag_id=origin.tags[0].id if origin.tags else None, level=origin.level, type=origin.type)
    session.add(g)
    session.flush()
    g.code = f"N-{g.id:06d}"
    return g


def ensure_group(session: Session, q: Question, label: str | None = None) -> VariantGroup:
    """Nhóm của câu `q`; câu chưa có nhóm thì tạo nhóm mới với `q` là câu gốc."""
    g = get_group(session, q.variant_group)
    if g is None:
        g = new_group(session, q, label)
        q.variant_group = g.code
    elif label and not g.label:
        g.label = label.strip()
    return g


def group_size(session: Session, code: str) -> int:
    return session.scalar(select(func.count()).select_from(Question).where(Question.variant_group == code)) or 0


def _fix_origin(session: Session, g: VariantGroup) -> None:
    """Câu gốc rời nhóm: câu cũ nhất còn lại thành câu gốc; nhóm hết câu thì xoá."""
    members = list(session.scalars(select(Question).where(Question.variant_group == g.code).order_by(Question.id)))
    if not members:
        session.delete(g)
    elif g.origin_code not in {m.code for m in members}:
        g.origin_code = members[0].code


def set_group(session: Session, q: Question, code: str | None) -> VariantGroup | None:
    """Chuyển câu `q` sang nhóm `code` (None = tách khỏi nhóm, câu đứng riêng)."""
    target = None
    if code:
        target = get_group(session, code)
        if target is None:
            raise GroupError(f"không có nhóm {code}")
        if target.type is not None and target.type != q.type:
            raise GroupError(f"nhóm {code} gồm câu khác loại với câu {q.code}")
    old = get_group(session, q.variant_group)
    q.variant_group = target.code if target else None
    session.flush()
    if old is not None and old is not target:
        _fix_origin(session, old)
    return target


def merge_group(session: Session, questions: list[Question], label: str | None = None) -> VariantGroup:
    """Gộp các câu thành một nhóm: dùng nhóm lớn nhất mà một trong các câu đang thuộc về, hoặc tạo nhóm
    mới với câu cũ nhất là câu gốc. Các câu phải cùng loại."""
    if len(questions) < 2:
        raise GroupError("cần chọn ít nhất 2 câu để gộp")
    if len({q.type for q in questions}) > 1:
        raise GroupError("các câu trong một nhóm phải cùng loại câu")
    existing = [g for g in {get_group(session, q.variant_group) for q in questions} if g is not None]
    target = max(existing, key=lambda g: (group_size(session, g.code), -g.id)) if existing else new_group(session, min(questions, key=lambda q: q.id))
    if label and label.strip():
        target.label = label.strip()
    for q in questions:
        set_group(session, q, target.code)
    return target


def migrate_groups(session: Session) -> int:
    """Chuyển nhóm kiểu cũ (giá trị là mã câu gốc) sang bảng nhóm biến thể. Trả về số nhóm đã chuyển."""
    known = set(session.scalars(select(VariantGroup.code)))
    old = [v for v in session.scalars(select(Question.variant_group).where(Question.variant_group.is_not(None)).distinct())
           if v not in known]
    for value in old:
        members = list(session.scalars(select(Question).where(Question.variant_group == value).order_by(Question.id)))
        origin = next((m for m in members if m.code == value), members[0])
        g = new_group(session, origin)
        for m in members:
            m.variant_group = g.code
    if old:
        session.commit()
    return len(old)


def fix_groups(session: Session, codes) -> None:
    """Sau khi xoá câu: cập nhật câu gốc của các nhóm liên quan, xoá nhóm không còn câu nào."""
    for code in codes:
        g = get_group(session, code)
        if g is not None:
            _fix_origin(session, g)


def _merge_split(paths: list[list[str]]) -> list[list[str]]:
    """Ghép lại các thẻ bị tách nhầm ở dấu phẩy trong tên ("... / Độc lập tuyến tính" + "cơ sở và số chiều / ...")."""
    from .parser import _norm, known_names

    names = known_names()
    paths = [list(p) for p in paths]
    changed = True
    while changed and len(paths) > 1:
        changed = False
        for a in paths:
            for b in paths:
                if a is b:
                    continue
                joined = f"{a[-1]}, {b[0]}"
                key = _norm(joined)
                lone = len(paths) == 2 and b[0][:1].islower()
                if lone or any(n.startswith(key) for n in names):
                    merged = a[:-1] + [joined] + b[1:]
                    paths = [p for p in paths if p is not a and p is not b] + [merged]
                    changed = True
                    break
            if changed:
                break
    return paths


def repair_split_tags(session: Session, dry_run: bool = False) -> list[dict]:
    """Sửa thẻ của các câu import trước đây bị tách đôi ở dấu phẩy trong tên chủ đề. Trả về các thay đổi
    {"code", "before", "after"} (đường dẫn tên " / "); `dry_run` thì chỉ liệt kê, không sửa."""
    from .parser import _norm, known_names, merge_slashes

    multi = select(QuestionTag.question_id).group_by(QuestionTag.question_id).having(func.count() > 1)
    ids = set(session.scalars(multi))
    # tên có dấu "/" ("True / False / Not Given") bị tách thành nhiều tầng thẻ
    heads = {n.split(" / ")[0] for n in known_names() if " / " in n}
    if heads:
        roots = [t.path for t in session.scalars(select(TaxonomyNode)) if _norm(t.name) in heads]
        for path in roots:
            ids.update(session.scalars(select(QuestionTag.question_id).join(
                TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id).where(
                TaxonomyNode.path.like(path + "/%"))))
    changes: list[dict] = []
    old_paths: set[str] = set()
    for q in session.scalars(select(Question).where(Question.id.in_(ids)).order_by(Question.id)):
        before = [tag_names(t) for t in q.tags]
        after = [merge_slashes(p) for p in _merge_split(before)]
        if after == before:
            continue
        changes.append({"code": q.code, "before": [" / ".join(p) for p in before],
                        "after": [" / ".join(p) for p in after]})
        if dry_run:
            continue
        old_paths.update(t.path for t in q.tags)
        q.tags = list({id(n): n for n in (get_or_create_path(session, p) for p in after)}.values())
    if changes and not dry_run:
        session.flush()
        for path in old_paths:
            prune_tags(session, path)
        session.commit()
    return changes


def tag_tree_full(session: Session, order: dict[str, int] | None = None,
                  skeleton: list[list[str]] | None = None) -> list[dict]:
    """Cây thẻ dạng danh sách {path, name, names, depth, count} theo thứ tự cây. Các đường dẫn tên trong
    `skeleton` (khung chương trình: lớp, chương, chủ đề, dạng) luôn có mặt, kể cả khi chưa có câu nào.
    Số câu tính một lần cho cả cây (không truy vấn từng nút)."""
    order = order or {}
    nodes: dict[str, dict] = {}
    by_id: dict[int, TaxonomyNode] = {n.id: n for n in session.scalars(select(TaxonomyNode))}

    def names_of(n: TaxonomyNode) -> list[str]:
        out = []
        cur: TaxonomyNode | None = n
        while cur is not None:
            out.append(cur.name)
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
        return out[::-1]

    def add(path: str, names: list[str]) -> None:
        if path in nodes:
            return
        parent = path.rsplit("/", 1)[0] if "/" in path else None
        if parent is not None:
            add(parent, names[:-1])
        nodes[path] = {"path": path, "name": names[-1], "names": names, "parent": parent, "qs": set()}

    for n in by_id.values():
        add(n.path, names_of(n))
    for names in skeleton or []:
        names = [x for x in names if x]
        if names:
            add("/".join(slugify(x) for x in names), names)
    for path, qid in session.execute(
            select(TaxonomyNode.path, QuestionTag.question_id).join(QuestionTag, QuestionTag.node_id == TaxonomyNode.id)):
        p: str | None = path
        while p is not None and p in nodes:
            nodes[p]["qs"].add(qid)
            p = nodes[p]["parent"]

    children: dict[str | None, list[dict]] = {}
    for node in sorted(nodes.values(), key=lambda x: (order.get(x["path"], len(order)), x["name"])):
        children.setdefault(node["parent"], []).append(node)
    out: list[dict] = []

    def visit(node: dict, depth: int) -> None:
        out.append({"path": node["path"], "name": node["name"], "names": node["names"], "depth": depth,
                    "count": len(node["qs"])})
        for child in children.get(node["path"], []):
            visit(child, depth + 1)

    for root in children.get(None, []):
        visit(root, 0)
    return out
