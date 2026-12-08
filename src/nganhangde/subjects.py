"""Môn học (Toán, Tiếng Anh). Môn của câu hỏi, lý thuyết, đề suy ra từ gốc thẻ: gốc thẻ là một lớp /
học phần trong khung chương trình của môn đó ("Tiếng Anh 12", "IELTS"...). Câu không có thẻ môn
khác thuộc môn Toán, nên dữ liệu cũ không cần chuyển."""

from __future__ import annotations

from sqlalchemy import false, or_, select

from .models import QuestionTag, TaxonomyNode

TOAN = "Toán"
ANH = "Tiếng Anh"
SUBJECTS = [TOAN, ANH]


def normalize(mon: str | None) -> str | None:
    """Tên môn hợp lệ hoặc None (không lọc). Nhận cả "toan" / "anh"."""
    if not mon:
        return None
    m = {"toan": TOAN, "anh": ANH, "tieng-anh": ANH}.get(mon.strip().lower(), mon.strip())
    return m if m in SUBJECTS else None


def roots() -> dict[str, list[str]]:
    """Môn -> slug các gốc thẻ (lớp / học phần) theo khung chương trình."""
    from .aigen import load_curriculum

    out: dict[str, list[str]] = {m: [] for m in SUBJECTS}
    for g in load_curriculum():
        out.setdefault(g["mon"], []).append(g["slug"])
    return out


def foreign_roots() -> list[str]:
    """Gốc thẻ của các môn không phải Toán (để nhận ra câu môn khác)."""
    return [r for m, rs in roots().items() if m != TOAN for r in rs]


def of_path(path: str | None) -> str:
    """Môn của một đường dẫn thẻ (slug hoặc tên)."""
    if not path:
        return TOAN
    from .parser import slugify

    root = slugify(path.split("/")[0].strip())
    for m, rs in roots().items():
        if root in rs:
            return m
    return TOAN


def of_paths(paths) -> str:
    """Môn của một câu theo các thẻ: có thẻ thuộc môn khác Toán thì là môn đó."""
    for p in paths or []:
        m = of_path(p)
        if m != TOAN:
            return m
    return TOAN


def _ids_with_roots(slugs: list[str]):
    conds = [(TaxonomyNode.path == s) | TaxonomyNode.path.startswith(s + "/") for s in slugs]
    return (
        select(QuestionTag.question_id)
        .join(TaxonomyNode, TaxonomyNode.id == QuestionTag.node_id)
        .where(or_(*conds) if conds else false())
    )


def question_filter(mon: str | None, id_column):
    """Điều kiện SQLAlchemy chọn câu thuộc môn `mon` (None = không lọc)."""
    mon = normalize(mon)
    if mon is None:
        return None
    if mon == TOAN:
        others = foreign_roots()
        return ~id_column.in_(_ids_with_roots(others)) if others else None
    return id_column.in_(_ids_with_roots(roots().get(mon, [])))
