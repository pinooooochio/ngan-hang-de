"""Thư mục xếp đề thi và chuyên đề: người soạn tự tạo, riêng từng môn, lồng nhiều cấp. Mỗi đề / chuyên đề nằm
trong tối đa một thư mục; không thuộc thư mục nào là "Chưa phân loại"."""

from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import subjects
from .models import Exam, Folder, TopicDoc

KINDS = {"de": Exam, "chuyende": TopicDoc}
MAX_DEPTH = 6


class FolderError(Exception):
    pass


def item_model(kind: str):
    try:
        return KINDS[kind]
    except KeyError:
        raise FolderError(f"loại thư mục không hợp lệ: {kind}")


def get(session: Session, folder_id: int | None, kind: str | None = None) -> Folder | None:
    if folder_id is None:
        return None
    f = session.get(Folder, folder_id)
    if f is None or (kind and f.kind != kind):
        raise FolderError(f"không có thư mục #{folder_id}")
    return f


def all_folders(session: Session, kind: str, mon: str | None = None) -> list[Folder]:
    stmt = select(Folder).where(Folder.kind == kind)
    if mon:
        stmt = stmt.where(Folder.mon == subjects.normalize(mon))
    return list(session.scalars(stmt.order_by(Folder.position, Folder.name, Folder.id)))


def depth(session: Session, f: Folder) -> int:
    n, cur, seen = 1, f, {f.id}
    while cur.parent_id is not None:
        cur = session.get(Folder, cur.parent_id)
        if cur is None or cur.id in seen:
            break
        seen.add(cur.id)
        n += 1
    return n


def path_names(by_id: dict[int, Folder], folder_id: int | None) -> list[str]:
    names, seen = [], set()
    while folder_id is not None and folder_id in by_id and folder_id not in seen:
        seen.add(folder_id)
        f = by_id[folder_id]
        names.append(f.name)
        folder_id = f.parent_id
    return names[::-1]


def tree_json(session: Session, kind: str, mon: str | None) -> list[dict]:
    """Danh sách phẳng theo thứ tự cây: id, parent_id, name, depth, n (số mục nằm ngay trong thư mục),
    total (kể cả thư mục con)."""
    model = item_model(kind)
    folders = all_folders(session, kind, mon)
    counts = dict(session.execute(select(model.folder_id, func.count()).where(model.folder_id.is_not(None))
                                  .group_by(model.folder_id)).all())
    children: dict[int | None, list[Folder]] = {}
    ids = {f.id for f in folders}
    for f in folders:
        children.setdefault(f.parent_id if f.parent_id in ids else None, []).append(f)
    out: list[dict] = []

    def walk(parent: int | None, d: int) -> int:
        total = 0
        for f in children.get(parent, []):
            row = {"id": f.id, "parent_id": f.parent_id if f.parent_id in ids else None, "name": f.name,
                   "depth": d, "n": counts.get(f.id, 0)}
            out.append(row)
            row["total"] = row["n"] + walk(f.id, d + 1)
            total += row["total"]
        return total

    walk(None, 0)
    return out


def _check_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise FolderError("tên thư mục trống")
    return name[:200]


def create(session: Session, kind: str, mon: str, name: str, parent_id: int | None = None) -> Folder:
    item_model(kind)
    mon = subjects.normalize(mon)
    if mon is None:
        raise FolderError("môn học không hợp lệ")
    parent = get(session, parent_id, kind)
    if parent is not None:
        if parent.mon != mon:
            raise FolderError("thư mục cha thuộc môn khác")
        if depth(session, parent) >= MAX_DEPTH:
            raise FolderError(f"thư mục lồng tối đa {MAX_DEPTH} cấp")
    last = session.scalar(select(func.max(Folder.position)).where(Folder.kind == kind, Folder.mon == mon,
                                                                 Folder.parent_id.is_(parent_id) if parent_id is None
                                                                 else Folder.parent_id == parent_id))
    f = Folder(kind=kind, mon=mon, name=_check_name(name), parent_id=parent_id, position=(last or 0) + 1)
    session.add(f)
    session.flush()
    return f


def descendants(session: Session, f: Folder) -> set[int]:
    out, todo = set(), [f.id]
    while todo:
        cur = todo.pop()
        for (cid,) in session.execute(select(Folder.id).where(Folder.parent_id == cur)):
            if cid not in out:
                out.add(cid)
                todo.append(cid)
    return out


def update_folder(session: Session, f: Folder, name: str | None = None, parent_id: int | None | bool = False) -> Folder:
    """Đổi tên và / hoặc chuyển thư mục (parent_id None: lên cấp gốc; False: giữ nguyên)."""
    if name is not None:
        f.name = _check_name(name)
    if parent_id is not False:
        if parent_id is not None:
            parent = get(session, parent_id, f.kind)
            if parent.id == f.id or parent.id in descendants(session, f):
                raise FolderError("không chuyển được thư mục vào chính nó hoặc thư mục con của nó")
            if parent.mon != f.mon:
                raise FolderError("thư mục cha thuộc môn khác")

            def height(x: Folder) -> int:
                kids = list(session.scalars(select(Folder).where(Folder.parent_id == x.id)))
                return 1 + max((height(k) for k in kids), default=0)

            if depth(session, parent) + height(f) > MAX_DEPTH:
                raise FolderError(f"thư mục lồng tối đa {MAX_DEPTH} cấp")
        f.parent_id = parent_id
    session.flush()
    return f


def delete(session: Session, f: Folder) -> dict:
    """Xoá thư mục: thư mục con và các mục bên trong chuyển lên thư mục cha (gốc thì về Chưa phân loại)."""
    model = item_model(f.kind)
    moved = session.execute(update(model).where(model.folder_id == f.id).values(folder_id=f.parent_id)).rowcount
    subs = session.execute(update(Folder).where(Folder.parent_id == f.id).values(parent_id=f.parent_id)).rowcount
    session.delete(f)
    session.flush()
    return {"moved": moved, "subfolders": subs}


def move_item(session: Session, kind: str, item, folder_id: int | None) -> None:
    f = get(session, folder_id, kind)
    if f is not None:
        mon = item_mon(kind, item)
        if f.mon != mon:
            raise FolderError(f"thư mục {f.name} thuộc môn {f.mon}, mục này môn {mon}")
    item.folder_id = folder_id
    session.flush()


def item_mon(kind: str, item) -> str:
    if kind == "de":
        return subjects.normalize((item.config or {}).get("mon")) or subjects.TOAN
    return subjects.of_paths([p.get("path") for p in (item.config or {}).get("parts", [])])


def quick(session: Session, kind: str, mon: str) -> list[Folder]:
    """Tạo nhanh thư mục cấp gốc theo lớp / học phần trong khung chương trình của môn (bỏ qua tên đã có)."""
    from .aigen import load_curriculum

    mon = subjects.normalize(mon) or subjects.TOAN
    have = {f.name for f in all_folders(session, kind, mon) if f.parent_id is None}
    out = []
    for g in load_curriculum():
        if subjects.normalize(g.get("mon")) == mon and g["ten"] not in have:
            out.append(create(session, kind, mon, g["ten"]))
            have.add(g["ten"])
    return out


def move_items(session: Session, kind: str, ids: list[int], folder_id: int | None) -> int:
    """Chuyển nhiều mục một lần (cùng loại); mục khác môn với thư mục thì báo lỗi, không chuyển mục nào."""
    model = item_model(kind)
    items = list(session.scalars(select(model).where(model.id.in_(ids))))
    if len(items) != len(set(ids)):
        raise FolderError("có mục không tồn tại")
    for it in items:
        move_item(session, kind, it, folder_id)
    return len(items)
